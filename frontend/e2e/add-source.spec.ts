import AxeBuilder from '@axe-core/playwright'
import { expect, type Locator, type Page, test, type TestInfo } from '@playwright/test'

import { routeSupabaseAuth, seedSession } from './fixtures'

/**
 * AC2.7 (UI half) and AC2.4 / AC2.6 through the UI, against the test-mode stack on :8001, where
 * `scripts/e2e_api.py` runs the API and the local worker in one process with fake AI and
 * ENABLE_YT_FETCH=false. `trail_test` persists across runs and identical text returns
 * `duplicate`, so every note and video id is unique per project and per run.
 */

const PIPELINE_TIMEOUT = 30_000

const WCAG_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']

function uniqueTag(info: TestInfo): string {
  const rand = Math.random().toString(36).slice(2, 10)
  return `${info.project.name}-${Date.now().toString(36)}-${rand}`
}

/** A few paragraphs, enough to give the chunker real text to split. */
function noteText(tag: string): string {
  return [
    `Study note ${tag}.`,
    'The forgetting curve describes how memory of new information decays over time when there ' +
      'is no attempt to retain it. Hermann Ebbinghaus measured it on himself in the 1880s by ' +
      'learning lists of nonsense syllables and testing his recall at increasing intervals.',
    'Spaced repetition counters the curve: each successful review at a growing interval makes ' +
      'the memory more stable, so the next review can wait longer. Active recall, where you ' +
      'retrieve the answer before seeing it, strengthens memory more than rereading does.',
    'Schedulers such as FSRS model stability and difficulty for every card and pick the next ' +
      'review date so that the predicted chance of recall stays near a target retention.',
  ].join('\n\n')
}

/** A YouTube video id (11 chars of [A-Za-z0-9_-]) that is new for this run. */
function uniqueVideoId(): string {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-'
  let id = ''
  for (let i = 0; i < 11; i++) id += alphabet[Math.floor(Math.random() * alphabet.length)]
  return id
}

const sourcesList = (page: Page) => page.getByRole('list', { name: 'Sources' })

/** The Library row whose link is the source's title. */
const sourceRow = (page: Page, title: string): Locator =>
  sourcesList(page)
    .getByRole('listitem')
    .filter({ has: page.getByRole('link', { name: title, exact: true }) })

const statusChip = (scope: Locator) => scope.locator('[data-status]').first()

async function openAddSource(page: Page) {
  await page.goto('/library')
  await expect(page.getByRole('heading', { level: 1, name: 'Library' })).toBeVisible()
  await page.getByRole('button', { name: 'Add source', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: 'Add a source' })
  await expect(dialog).toBeVisible()
  return dialog
}

async function addNote(page: Page, title: string, text: string) {
  const dialog = await openAddSource(page)
  await dialog.getByRole('tab', { name: 'Notes' }).click()
  await dialog.getByLabel('Title').fill(title)
  await dialog.getByLabel('Your notes').fill(text)
  await dialog.getByRole('button', { name: 'Add to library' }).click()
  return dialog
}

async function expectNoAxeViolations(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(WCAG_TAGS).analyze()
  expect(results.violations).toEqual([])
}

test.describe('Add source (AC2.7)', () => {
  test.beforeEach(async ({ page }) => {
    await routeSupabaseAuth(page)
    await seedSession(page)
  })

  test('notes: add → Ready → visible in Library → detail page opens', async ({ page }, info) => {
    const tag = uniqueTag(info)
    const title = `E2E note ${tag}`

    const create = page.waitForResponse(
      (r) => r.url().endsWith('/api/v1/sources') && r.request().method() === 'POST',
    )
    const dialog = await addNote(page, title, noteText(tag))
    expect((await create).status()).toBe(202)
    await expect(dialog).toBeHidden()

    const row = sourceRow(page, title)
    await expect(row).toBeVisible()
    await expect(statusChip(row)).toHaveAttribute('data-status', 'ready', {
      timeout: PIPELINE_TIMEOUT,
    })
    await expect(row).toContainText('Ready')
    await expectNoAxeViolations(page)

    await row.getByRole('link', { name: title, exact: true }).click()
    await expect(page).toHaveURL(/\/library\/[0-9a-f-]{36}$/)
    const article = page.getByRole('article')
    await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible()
    await expect(statusChip(article)).toHaveAttribute('data-status', 'ready')
    await expect(page.getByRole('heading', { level: 2, name: 'Text preview' })).toBeVisible()
    await expect(article).toContainText(`Study note ${tag}.`)
    await expectNoAxeViolations(page)
  })

  test('YouTube: Needs your input → paste transcript → Continue → Ready', async ({
    page,
  }, info) => {
    const videoId = uniqueVideoId()
    const title = `YouTube video ${videoId}`

    const dialog = await openAddSource(page)
    await dialog
      .getByLabel('Article or YouTube link')
      .fill(`https://www.youtube.com/watch?v=${videoId}`)
    await dialog.getByRole('button', { name: 'Add to library' }).click()
    await expect(dialog).toBeHidden()

    const row = sourceRow(page, title)
    await expect(statusChip(row)).toHaveAttribute('data-status', 'needs_input', {
      timeout: PIPELINE_TIMEOUT,
    })
    await expect(row).toContainText('Needs your input')

    await row.getByRole('link', { name: title, exact: true }).click()
    const panel = page.getByRole('region', { name: 'Needs transcript' })
    await expect(panel).toBeVisible()
    await expect(panel).toContainText('Show transcript')
    await expectNoAxeViolations(page)

    await panel.getByLabel('Transcript').fill(noteText(`transcript ${uniqueTag(info)}`))
    await panel.getByRole('button', { name: 'Continue' }).click()

    const article = page.getByRole('article')
    await expect(statusChip(article)).toHaveAttribute('data-status', 'ready', {
      timeout: PIPELINE_TIMEOUT,
    })
    await expect(panel).toBeHidden()
  })

  test('duplicate: resubmitting the same note says it is already in the library', async ({
    page,
  }, info) => {
    const tag = uniqueTag(info)
    const title = `E2E dup ${tag}`
    const text = noteText(tag)

    const first = await addNote(page, title, text)
    await expect(first).toBeHidden()
    await expect(sourceRow(page, title)).toBeVisible()

    const dup = page.waitForResponse(
      (r) => r.url().endsWith('/api/v1/sources') && r.request().method() === 'POST',
    )
    const second = await addNote(page, `${title} again`, text)
    const res = await dup
    expect(res.status()).toBe(200)
    expect(await res.json()).toMatchObject({ duplicate: true, job_id: null })

    const notice = second.getByRole('status').filter({ hasText: 'already in your library' })
    await expect(notice).toBeVisible()
    await expect(notice).toContainText(title)
    await notice.getByRole('link', { name: 'Open it' }).click()
    await expect(page.getByRole('heading', { level: 1, name: title })).toBeVisible()

    // Nothing new was created: one row for the original title, none for the resubmission.
    await page.goto('/library')
    await expect(sourceRow(page, title)).toHaveCount(1)
    await expect(sourceRow(page, `${title} again`)).toHaveCount(0)
  })
})
