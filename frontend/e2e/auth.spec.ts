import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'

import { E2E_API_URL, E2E_USER } from './env'
import { accessToken, AUTH_STORAGE_KEY, routeSupabaseAuth } from './fixtures'

/**
 * AC1.4 with test-mode auth: GoTrue (`/auth/v1/*`) is faked with page.route; the JWT is a real
 * test-mode token, so every `/api/v1/*` call hits the real test-mode API on :8001 and must pass
 * its JWT verification. No real Supabase project is contacted.
 */

const PASSWORD = 'correct-horse-battery'

/** The Account section of Settings, whose email comes from GET /api/v1/me (not the session). */
const accountSection = (page: Page) => page.getByRole('region', { name: 'Account' })

const todayHeading = (page: Page) => page.getByRole('heading', { level: 1, name: 'Today' })

const apiResponse = (page: Page, path: string) =>
  page.waitForResponse((r) => r.url() === `${E2E_API_URL}${path}` && r.request().method() === 'GET')

async function signInWithPassword(page: Page, password = PASSWORD) {
  await page.getByLabel('Email', { exact: true }).fill(E2E_USER.email)
  await page.getByLabel('Password', { exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
}

async function storedSession(page: Page): Promise<string | null> {
  return page.evaluate((key) => window.localStorage.getItem(key), AUTH_STORAGE_KEY)
}

test.describe('Auth (AC1.4)', () => {
  test('password login lands on Today; Today and Settings get 200s from the real API', async ({
    page,
  }) => {
    const calls = await routeSupabaseAuth(page, { password: PASSWORD })
    await page.goto('/')
    await expect(page).toHaveURL(/\/login$/)

    const health = apiResponse(page, '/healthz')
    await signInWithPassword(page)

    await expect(todayHeading(page)).toBeVisible()
    await expect(page).toHaveURL(/\/$/)
    expect((await health).status()).toBe(200)
    await expect(page.getByText('API: ok')).toBeVisible()
    expect(calls).toContain('token:password')

    const me = apiResponse(page, '/api/v1/me')
    await page.goto('/settings')
    const meResponse = await me
    expect(meResponse.status()).toBe(200)
    expect(await meResponse.request().headerValue('authorization')).toBe(`Bearer ${accessToken()}`)
    expect(await meResponse.json()).toMatchObject({ id: E2E_USER.id, email: E2E_USER.email })
    await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible()
    await expect(accountSection(page).getByText(E2E_USER.email, { exact: true })).toBeVisible()
  })

  test('wrong password shows a friendly error and stays on /login', async ({ page }) => {
    const calls = await routeSupabaseAuth(page, { password: PASSWORD })
    await page.goto('/login')
    await signInWithPassword(page, 'not-the-password')

    const alert = page.getByRole('alert')
    await expect(alert).toHaveText("That email and password don't match. Check them and try again.")
    // The raw provider message is never shown.
    await expect(page.getByText('Invalid login credentials')).toHaveCount(0)
    await expect(page).toHaveURL(/\/login$/)
    await expect(page.getByLabel('Password', { exact: true })).toHaveAttribute(
      'aria-invalid',
      'true',
    )
    expect(calls).toEqual(['token:password'])
    expect(await storedSession(page)).toBeNull()
  })

  test('magic link: request shows "check your email"; the emailed link signs in', async ({
    page,
  }) => {
    const calls = await routeSupabaseAuth(page)
    await page.goto('/login')
    await page.getByRole('button', { name: 'Email me a link instead' }).click()
    await page.getByLabel('Email', { exact: true }).fill(E2E_USER.email)
    await page.getByRole('button', { name: 'Email me a link' }).click()

    await expect(page.getByRole('heading', { level: 1, name: 'Check your email' })).toBeVisible()
    await expect(page.getByRole('status')).toContainText(E2E_USER.email)
    expect(calls).toEqual(['otp'])

    // The emailed link goes through GoTrue's /verify, which redirects to emailRedirectTo
    // (`<origin>/auth/callback`) with the session in the hash (implicit flow).
    const expiresAt = Math.floor(Date.now() / 1000) + 3600
    const hash = new URLSearchParams({
      access_token: accessToken(),
      refresh_token: 'e2e-refresh-token',
      expires_in: '3600',
      expires_at: String(expiresAt),
      token_type: 'bearer',
      type: 'magiclink',
    })
    await page.goto(`/auth/callback#${hash.toString()}`)

    await expect(todayHeading(page)).toBeVisible()
    await expect(page).toHaveURL(/\/$/)
    expect(calls).toContain('user')
    // The tokens are consumed from the URL, not left in the address bar.
    await expect(page).not.toHaveURL(/access_token/)
    expect(await storedSession(page)).toContain(accessToken())

    // The session works against the real API.
    const me = apiResponse(page, '/api/v1/me')
    await page.goto('/settings')
    expect((await me).status()).toBe(200)
    await expect(accountSection(page).getByText(E2E_USER.email, { exact: true })).toBeVisible()
  })

  test('magic link: an expired or reused link explains itself on /auth/callback', async ({
    page,
  }) => {
    await routeSupabaseAuth(page)
    await page.goto(
      '/auth/callback#error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid+or+has+expired',
    )
    await expect(
      page.getByRole('heading', { level: 1, name: "We couldn't sign you in" }),
    ).toBeVisible()
    await expect(page.getByRole('alert')).toContainText('expired or was already used')
    await expect(page.getByText('Email link is invalid')).toHaveCount(0)
    await expect(page).not.toHaveURL(/error/)
    await page.getByRole('link', { name: 'Back to sign in' }).click()
    await expect(page).toHaveURL(/\/login$/)
    expect(await storedSession(page)).toBeNull()
  })

  test('reload keeps the session; sign out returns to /login and stays signed out', async ({
    page,
  }) => {
    const calls = await routeSupabaseAuth(page, { password: PASSWORD })
    await page.goto('/login')
    await signInWithPassword(page)
    await expect(todayHeading(page)).toBeVisible()

    await page.reload()
    await expect(todayHeading(page)).toBeVisible()
    await expect(page).toHaveURL(/\/$/)

    await page.goto('/settings')
    await expect(accountSection(page).getByText(E2E_USER.email, { exact: true })).toBeVisible()
    await page.reload()
    await expect(accountSection(page).getByText(E2E_USER.email, { exact: true })).toBeVisible()

    await accountSection(page).getByRole('button', { name: 'Sign out' }).click()
    await expect(page).toHaveURL(/\/login$/)
    await expect(page.getByRole('heading', { level: 1, name: 'Sign in to Trail' })).toBeVisible()
    expect(calls).toContain('logout')
    expect(await storedSession(page)).toBeNull()

    await page.goto('/')
    await expect(page).toHaveURL(/\/login$/)
    await page.goto('/settings')
    await expect(page).toHaveURL(/\/login$/)
  })

  test('unauthenticated /settings redirects to /login, then back to /settings after sign-in', async ({
    page,
  }) => {
    await routeSupabaseAuth(page, { password: PASSWORD })
    await page.goto('/settings')
    await expect(page).toHaveURL(/\/login$/)
    await expect(page.getByRole('heading', { level: 1, name: 'Sign in to Trail' })).toBeVisible()

    await signInWithPassword(page)
    await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible()
    await expect(page).toHaveURL(/\/settings$/)
  })

  test('/login has no detectable accessibility violations', async ({ page }) => {
    await page.goto('/login')
    await expect(page.getByRole('heading', { level: 1, name: 'Sign in to Trail' })).toBeVisible()
    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze()
    expect(results.violations).toEqual([])
  })
})
