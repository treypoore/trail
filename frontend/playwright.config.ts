import { defineConfig, devices } from '@playwright/test'

import { E2E_API_PORT, E2E_API_URL, E2E_SUPABASE_URL, E2E_WEB_PORT } from './e2e/env'

/**
 * Golden-path E2E against a dedicated, test-mode stack that never touches the dev servers:
 * - API on :8001 (`backend/scripts/e2e_api.py`): ENV=test, AUTH_TEST_MODE=true, Docker `trail_test`
 *   (migrated to head on start). Never the dev DB, never `make dev`'s :8000.
 * - Vite on :5174, pointed at that API, with a fake Supabase URL. Process env wins over
 *   `.env.local`, so the dev Supabase project is never contacted; specs route `**\/auth/v1/*`.
 * - `e2e/global-setup.ts` mints a test-mode JWT (`backend/scripts/mint_test_token.py`).
 *
 * Two viewports: 390px mobile (Review / Add Source target) and 1280px desktop (Map / Library).
 * `E2E_BASE_URL` skips starting the local servers (for running against an already-deployed UI).
 */
const baseURL = process.env.E2E_BASE_URL ?? `http://localhost:${E2E_WEB_PORT}`

export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['github'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'desktop-1280',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 800 } },
    },
    {
      name: 'mobile-390',
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 390, height: 844 },
        isMobile: true,
        hasTouch: true,
        deviceScaleFactor: 3,
      },
    },
  ],
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : [
        {
          name: 'api (test mode)',
          command: `uv run --no-sync python scripts/e2e_api.py --port ${E2E_API_PORT}`,
          cwd: '../backend',
          url: `${E2E_API_URL}/healthz`,
          env: {
            ENV: 'test',
            PYTHONPATH: 'src',
            SUPABASE_URL: E2E_SUPABASE_URL,
            CORS_ORIGINS: `http://localhost:${E2E_WEB_PORT},http://127.0.0.1:${E2E_WEB_PORT}`,
          },
          // Dedicated port: never attach to a stray (possibly non-test-mode) server.
          reuseExistingServer: false,
          timeout: 120_000,
          stdout: 'ignore',
          stderr: 'pipe',
        },
        {
          name: 'web',
          command: `npm run dev -- --port ${E2E_WEB_PORT} --strictPort`,
          url: baseURL,
          env: {
            VITE_API_BASE_URL: E2E_API_URL,
            VITE_SUPABASE_URL: E2E_SUPABASE_URL,
            VITE_SUPABASE_ANON_KEY: 'e2e-fake-anon-key',
            VITE_ENABLE_GOOGLE: 'false',
          },
          reuseExistingServer: false,
          timeout: 60_000,
        },
      ],
})
