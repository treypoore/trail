/**
 * Fixed ports and URLs for the dedicated e2e stack (see playwright.config.ts). Distinct from
 * `make dev` (:8000 / :5173) so a running dev stack is never reused or disturbed.
 */
export const E2E_API_PORT = 8001
export const E2E_WEB_PORT = 5174
export const E2E_API_URL = `http://localhost:${E2E_API_PORT}`

/**
 * Fake Supabase origin shared by Vite (`VITE_SUPABASE_URL`), the test-mode API and the token
 * minter (`SUPABASE_URL`, which sets the JWT issuer). Nothing listens here: specs fulfil the
 * `/auth/v1/*` calls they need with `page.route`, and anything unrouted fails fast.
 */
export const E2E_SUPABASE_URL = 'http://127.0.0.1:54399'

/** The single e2e user. JIT-provisioned in `trail_test` by the first `/api/v1/me` call. */
export const E2E_USER = {
  id: '0e2e0000-0000-4000-8000-000000000001',
  email: 'e2e-user@example.com',
} as const

/** globalSetup puts the minted JWT here; Playwright passes it on to the workers. */
export const ACCESS_TOKEN_ENV = 'E2E_ACCESS_TOKEN'
