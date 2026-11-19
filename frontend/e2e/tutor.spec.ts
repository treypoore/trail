import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page, type TestInfo } from '@playwright/test'

import { E2E_API_URL } from './env'
import { accessToken, routeSupabaseAuth, seedSession } from './fixtures'

/**
 * AC5.4 / AC5.5: the tutor through the UI (fake AI, `backend/scripts/e2e_api.py`).
 * The fake embedder has no semantic similarity, so the in-scope question reuses words that all
 * appear in one chunk (keyword path) and the out-of-scope question shares none (relevance floor).
 */

const PIPELINE_TIMEOUT = 30_000
const IN_SCOPE_QUESTION = 'forgetting curve spaced repetition'
const OUT_OF_SCOPE_QUESTION = 'quantum chromodynamics gluon confinement'

function uniqueTag(info: TestInfo): string {
  const rand = Math.random().toString(36).slice(2, 10)
  return `${info.project.name}-${Date.now().toString(36)}-${rand}`
}

async function addNoteAndWaitReady(page: Page, tag: string): Promise<string> {
  const title = `E2E tutor ${tag}`
  const text = [
    `Study note ${tag}.`,
    'The forgetting curve describes how memory of new information decays over time when there ' +
      'is no attempt to retain it. Spaced repetition counters the curve: each successful review ' +
      'at a growing interval makes the memory more stable.',
  ].join('\n\n')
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
  const href = await row.getByRole('link', { name: title, exact: true }).getAttribute('href')
  return href!.split('/').pop()!
}

async function axeClean(page: Page) {
  const results = await new AxeBuilder({ page }).analyze()
  const bad = results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')
  expect(bad, JSON.stringify(bad.map((v) => v.id))).toEqual([])
}

async function ask(page: Page, question: string) {
  const box = page.getByRole('textbox', { name: /ask a question/i })
  await box.fill(question)
  await box.press('Enter')
}

test.describe('Tutor', () => {
  let sourceId: string | null = null
  test.afterEach(async ({ request }) => {
    if (!sourceId) return
    await request.delete(`${E2E_API_URL}/api/v1/sources/${sourceId}`, {
      headers: { Authorization: `Bearer ${accessToken()}` },
    })
    sourceId = null
  })
  test.beforeEach(async ({ page }) => {
    await routeSupabaseAuth(page)
    await seedSession(page)
  })

  test('cited answer opens the drawer; out-of-scope gets not-in-sources; axe clean', async ({
    page,
  }, info) => {
    test.setTimeout(120_000)
    sourceId = await addNoteAndWaitReady(page, uniqueTag(info))

    // Deep-link scope keeps retrieval on this test's note only.
    await page.goto(`/tutor?scope=source:${sourceId}`)
    await axeClean(page)
    await page.getByRole('button', { name: 'Start chat' }).click()
    await expect(page).toHaveURL(/\/tutor\/[0-9a-f-]{36}$/)

    await ask(page, IN_SCOPE_QUESTION)
    const chip = page.getByRole('button', { name: /^Citation 1:/ }).first()
    await expect(chip).toBeVisible({ timeout: PIPELINE_TIMEOUT })
    await expect(page.getByRole('log').getByText('AI').first()).toBeVisible()

    await chip.click()
    const drawer = page.getByRole('dialog')
    const mark = drawer.locator('mark')
    await expect(mark).toBeVisible()
    await expect(mark).not.toHaveText('')
    await expect(drawer.getByText(/Study note|forgetting curve/).first()).toBeVisible()
    await expect(drawer.getByRole('link', { name: /Open source/ })).toHaveAttribute(
      'href',
      `/library/${sourceId}`,
    )
    await page.keyboard.press('Escape')
    await expect(drawer).toBeHidden()
    await expect(chip).toBeFocused()

    await ask(page, OUT_OF_SCOPE_QUESTION)
    await expect(page.getByText("I couldn't find that in your sources.")).toBeVisible({
      timeout: PIPELINE_TIMEOUT,
    })
    await expect(page.getByRole('link', { name: 'Add a source' })).toHaveAttribute(
      'href',
      '/library',
    )
    await axeClean(page)
  })

  test('friendly messages for the daily limit and an unavailable tutor', async ({ page }) => {
    await page.goto('/tutor')
    await page.getByRole('button', { name: 'Start chat' }).click()
    await expect(page).toHaveURL(/\/tutor\/[0-9a-f-]{36}$/)

    let status = 429
    await page.route('**/api/v1/tutor/threads/*/messages', (route) =>
      route.request().method() === 'POST'
        ? route.fulfill({
            status,
            contentType: 'application/json',
            headers: { 'access-control-allow-origin': '*', 'retry-after': '3600' },
            body: JSON.stringify({
              error: { code: status === 429 ? 'rate_limited' : 'ai_unavailable', message: 'raw' },
            }),
          })
        : route.continue(),
    )

    await ask(page, 'anything')
    await expect(
      page.getByText("You've reached today's tutor limit. It resets tomorrow."),
    ).toBeVisible()

    status = 503
    await ask(page, 'anything again')
    await expect(
      page.getByText('The tutor is unavailable right now. Try again in a little while.'),
    ).toBeVisible()
    await expect(page.getByRole('button', { name: 'Retry' })).toBeVisible()
  })
})
