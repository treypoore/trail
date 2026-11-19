import AxeBuilder from '@axe-core/playwright'
import { expect, test, type TestInfo } from '@playwright/test'

import { E2E_API_URL } from './env'
import { accessToken, routeSupabaseAuth, seedSession } from './fixtures'

/**
 * AC4.2 / AC4.5: a full review session by keyboard alone (Space reveals, 1-4 rate), at 390x844.
 * Needs the e2e stack's fake AI to write cards (`backend/scripts/e2e_api.py`, FakeLLMProvider
 * derives up to 2 recall cards per concept from the source text).
 */

const PIPELINE_TIMEOUT = 45_000

const MIN_CARDS = 5

/**
 * ~2,200 words of DISTINCT sentences in 8 paragraphs, built deterministically. The fake provider
 * derives one concept per chunk (named after the chunk's first three words) and up to 2 cards
 * per concept; the chunker targets ~450 tokens, so this gives 6+ chunks and 5+ cards. Every
 * sentence opens with the per-run tag plus a unique adjective + noun pair, so concept names
 * (first three words) and card prompts never collide with other notes or earlier runs.
 */
function longNote(tag: string): string {
  const adjectives = [
    'patient',
    'curious',
    'steady',
    'careful',
    'vivid',
    'modest',
    'robust',
    'gentle',
    'rigorous',
    'playful',
    'focused',
    'resilient',
  ]
  const nouns = [
    'learner',
    'student',
    'reader',
    'teacher',
    'mentor',
    'writer',
    'scholar',
    'builder',
    'listener',
    'thinker',
    'explorer',
    'designer',
  ]
  const verbs = [
    'revisits',
    'questions',
    'summarizes',
    'connects',
    'rehearses',
    'sketches',
    'explains',
    'compares',
    'rewrites',
    'tests',
    'maps',
    'refines',
  ]
  const objects = [
    'early assumptions',
    'fresh examples',
    'difficult passages',
    'key definitions',
    'surprising results',
    'common mistakes',
    'worked problems',
    'rough diagrams',
    'older notes',
    'partial answers',
    'tricky exceptions',
    'central ideas',
  ]
  const endings = [
    'before moving on to the next chapter',
    'while the details are still fresh',
    'to see where understanding breaks down',
    'so that retrieval feels natural later',
    'because explaining aloud exposes gaps quickly',
    'which makes the material easier to apply',
    'and then checks each claim against the source',
    'until the pattern becomes obvious to everyone',
  ]
  const paragraphs: string[] = [`Study note ${tag}.`]
  let n = 0
  for (let p = 0; p < 8; p++) {
    const sentences: string[] = []
    for (let k = 0; k < 12; k++, n++) {
      const adj = adjectives[n % 12]!
      const noun = nouns[Math.floor(n / 12) % 12]!
      const verb = verbs[(n * 5 + p) % 12]!
      const obj = objects[(n * 7 + 3) % 12]!
      const end = endings[(n * 3 + p) % 8]!
      sentences.push(
        `${tag} ${adj} ${noun} number ${n + 1} ${verb} ${obj} ${end}, noting how topic ${p + 1} differs from topic ${((p + 3) % 8) + 1}.`,
      )
    }
    paragraphs.push(sentences.join(' '))
  }
  return paragraphs.join('\n\n')
}

test.use({ viewport: { width: 390, height: 844 } })

function uniqueTag(info: TestInfo): string {
  const rand = Math.random().toString(36).slice(2, 10)
  return `${info.project.name}-${Date.now().toString(36)}-${rand}`
}

test.describe('Review session', () => {
  // The e2e user persists across runs and the daily new-card cap counts first reviews, so delete
  // the note (cards and reviews cascade) afterwards to keep reruns independent.
  let createdSourceId: string | null = null
  test.afterEach(async ({ request }) => {
    if (!createdSourceId) return
    await request.delete(`${E2E_API_URL}/api/v1/sources/${createdSourceId}`, {
      headers: { Authorization: `Bearer ${accessToken()}` },
    })
    createdSourceId = null
  })

  test.beforeEach(async ({ page }) => {
    await routeSupabaseAuth(page)
    await seedSession(page)
  })

  test('keyboard-only session: intervals match the API, summary, no axe violations', async ({
    page,
    request,
  }, info) => {
    test.setTimeout(120_000)
    // The e2e user is shared and persistent: lift the daily new-card cap so earlier runs (which
    // start cards by rating them) can't starve this session's queue.
    const lifted = await request.patch(`${E2E_API_URL}/api/v1/me`, {
      headers: { Authorization: `Bearer ${accessToken()}` },
      data: { daily_new_card_limit: 200 },
    })
    expect(lifted.ok()).toBe(true)

    const tag = uniqueTag(info)
    const title = `E2E review ${tag}`
    const text = longNote(tag)

    // Setup (clicks are fine here): add a note and wait for Ready.
    await page.goto('/library')
    await page.getByRole('button', { name: 'Add source', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: 'Add a source' })
    await dialog.getByRole('tab', { name: 'Notes' }).click()
    await dialog.getByLabel('Title').fill(title)
    await dialog.getByLabel('Your notes').fill(text)
    await dialog.getByRole('button', { name: 'Add to library' }).click()
    await expect(dialog).toBeHidden()

    const row = page
      .getByRole('list', { name: 'Sources' })
      .getByRole('listitem')
      .filter({ has: page.getByRole('link', { name: title, exact: true }) })
    await expect(row.locator('[data-status]').first()).toHaveAttribute('data-status', 'ready', {
      timeout: PIPELINE_TIMEOUT,
    })
    await row.getByRole('link', { name: title, exact: true }).click()
    await expect(page).toHaveURL(/\/library\/[0-9a-f-]{36}$/)
    const sourceId = page.url().split('/').pop()!
    createdSourceId = sourceId

    // Review only this source's cards, so earlier runs don't change the session.
    type Queue = {
      items: {
        card: { id: string }
        preview: Record<'again' | 'hard' | 'good' | 'easy', { due: string; interval_text: string }>
      }[]
    }
    // Cards may land shortly after the source turns Ready: reload until enough are queued.
    let queue: Queue = { items: [] }
    await expect(async () => {
      const queueResponse = page.waitForResponse(
        (r) => r.url().includes('/api/v1/review/queue') && r.request().method() === 'GET',
      )
      await page.goto(`/review?source_id=${sourceId}&limit=${MIN_CARDS}`)
      queue = (await (await queueResponse).json()) as Queue
      expect(queue.items.length).toBe(MIN_CARDS)
    }).toPass({ timeout: PIPELINE_TIMEOUT })
    const total = queue.items.length

    await expect(page.getByRole('heading', { level: 2 }).first()).toBeVisible()
    await expect(page.getByText(`Card 1 of ${total}`)).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)

    // From here on: keyboard only.
    let checkedAxe = false
    for (let i = 0; i < total; i++) {
      const item = queue.items[i]!
      await expect(page.getByText(`Card ${i + 1} of ${total}`)).toBeVisible()
      await page.keyboard.press('Space')
      const group = page.getByRole('group', { name: 'How well did you remember?' })
      await expect(group).toBeVisible()

      if (!checkedAxe) {
        checkedAxe = true
        const results = await new AxeBuilder({ page }).analyze()
        const bad = results.violations.filter(
          (v) => v.impact === 'serious' || v.impact === 'critical',
        )
        expect(bad, JSON.stringify(bad.map((v) => v.id))).toEqual([])
      }

      const rating = [3, 1, 3, 2, 4][i % 5]!
      const name = (['again', 'hard', 'good', 'easy'] as const)[rating - 1]!
      const shown = await group
        .locator('button')
        .nth(rating - 1)
        .locator('span')
        .nth(1)
        .innerText()
      expect(shown).toBe(item.preview[name].interval_text)

      const posted = page.waitForResponse(
        (r) =>
          r.url().includes(`/api/v1/review/${item.card.id}`) && r.request().method() === 'POST',
      )
      await page.keyboard.press(String(rating))
      const res = await posted
      expect(res.status()).toBe(200)
      expect(res.request().headers()['idempotency-key']).toMatch(/^[0-9a-f-]{36}$/)
      const body = (await res.json()) as { due: string; interval_text: string }
      // AC4.2: what the button promised is what the server scheduled.
      expect(body.interval_text).toBe(item.preview[name].interval_text)
      expect(Math.abs(Date.parse(body.due) - Date.parse(item.preview[name].due))).toBeLessThan(
        120_000,
      )
    }

    const summary = page.getByRole('region', { name: /session complete/i })
    await expect(summary).toBeVisible()
    await expect(summary).toContainText(new RegExp(`reviewed ${total} cards?`))
    await expect(summary).toContainText(/recalled \d+%/)
    await expect(summary).toContainText(/Next card due/)
  })
})
