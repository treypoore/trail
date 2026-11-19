import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

import { seedSession } from './fixtures'

const SECTIONS = ['Today', 'Library', 'Review', 'Tutor', 'Map', 'Reports', 'Settings'] as const

test.describe('App shell', () => {
  // Every route except /login is behind auth: start each test signed in as the e2e user.
  test.beforeEach(async ({ page }) => {
    await seedSession(page)
  })

  test('Today shows the live API health (test-mode API on :8001)', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByRole('heading', { level: 1, name: 'Today' })).toBeVisible()
    await expect(page.getByText('API: ok')).toBeVisible()
    await page.screenshot({
      path: `test-results/screenshots/today-${test.info().project.name}.png`,
      fullPage: true,
    })
  })

  test('every section is reachable from the navigation', async ({ page, isMobile }) => {
    await page.goto('/')
    // Pick the nav by viewport, not by computed visibility: `visible=true` matches BOTH the sidebar
    // and the bottom bar whenever the stylesheet has not been applied yet (a strict-mode violation).
    const nav = isMobile
      ? page.locator('nav[aria-label="Primary"]:not(aside *)')
      : page.locator('aside nav[aria-label="Primary"]')

    for (const label of SECTIONS) {
      const inMore = isMobile && ['Map', 'Reports', 'Settings'].includes(label)
      if (inMore) {
        await nav.getByRole('button', { name: 'More' }).click()
        await page.getByRole('dialog', { name: 'More' }).getByRole('link', { name: label }).click()
      } else {
        await nav.getByRole('link', { name: label }).click()
      }
      await expect(page.getByRole('heading', { level: 1, name: label })).toBeVisible()
    }
  })

  test('shows a friendly error with retry when the API is down', async ({ page }) => {
    await page.route('**/healthz', (route) => route.abort('connectionrefused'))
    await page.goto('/')

    const alert = page.getByRole('alert')
    // TanStack Query retries network errors twice before the error state shows.
    await expect(alert).toContainText('API: unreachable', { timeout: 15_000 })
    await expect(alert.getByRole('button', { name: 'Try again' })).toBeVisible()

    await page.unroute('**/healthz')
    await page.route('**/healthz', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: '{"status":"ok"}' }),
    )
    await alert.getByRole('button', { name: 'Try again' }).click()
    await expect(page.getByText('API: ok')).toBeVisible()
  })

  test('has no detectable accessibility violations', async ({ page }) => {
    await page.route('**/healthz', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: '{"status":"ok"}' }),
    )
    await page.goto('/')
    await expect(page.getByText('API: ok')).toBeVisible()

    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze()
    expect(results.violations).toEqual([])
  })

  test('keyboard users can skip to content', async ({ page }) => {
    await page.goto('/')
    await page.keyboard.press('Tab')
    const skip = page.getByRole('link', { name: 'Skip to content' })
    await expect(skip).toBeFocused()
    await expect(skip).toBeVisible()
  })
})
