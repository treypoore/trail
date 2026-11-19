import { expect, test, type TestInfo } from '@playwright/test'

import { routeSupabaseAuth, seedSession } from './fixtures'

/**
 * Concepts through the UI: add a note → Ready → concept chips appear → open the drawer → rename.
 * Needs the e2e stack's fake AI to extract concepts (`backend/scripts/e2e_api.py`).
 */

const PIPELINE_TIMEOUT = 30_000

function uniqueTag(info: TestInfo): string {
  const rand = Math.random().toString(36).slice(2, 10)
  return `${info.project.name}-${Date.now().toString(36)}-${rand}`
}

test.describe('Concepts', () => {
  test.beforeEach(async ({ page }) => {
    await routeSupabaseAuth(page)
    await seedSession(page)
  })

  test('note → chips → drawer → rename', async ({ page }, info) => {
    const tag = uniqueTag(info)
    const title = `E2E concepts ${tag}`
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
    await row.getByRole('link', { name: title, exact: true }).click()

    const chips = page.getByRole('list', { name: 'Concepts in this source' }).getByRole('button')
    await expect(chips.first()).toBeVisible({ timeout: PIPELINE_TIMEOUT })
    await chips.first().click()

    await expect(page).toHaveURL(/\?concept=[0-9a-f-]{36}$/)
    const drawer = page.getByRole('dialog')
    await expect(drawer.getByRole('heading', { name: 'Definition' })).toBeVisible()

    const newName = `Renamed ${Math.random().toString(36).slice(2, 8)}`
    await drawer.getByRole('button', { name: 'Rename', exact: true }).click()
    await drawer.getByLabel('Concept name').fill(newName)
    await drawer.getByRole('button', { name: 'Save name' }).click()

    await expect(drawer.getByRole('heading', { name: newName })).toBeVisible()
    await expect(drawer.getByText('Edited by you')).toBeVisible()
    await drawer.getByRole('button', { name: 'Close' }).click()
    await expect(page.getByRole('button', { name: new RegExp(newName) })).toBeVisible()
  })
})
