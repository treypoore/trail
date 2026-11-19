import { execFileSync } from 'node:child_process'
import path from 'node:path'

import { ACCESS_TOKEN_ENV, E2E_SUPABASE_URL, E2E_USER } from './env'

/**
 * Mints a test-mode JWT for the e2e user with `backend/scripts/mint_test_token.py` (ENV=test only).
 * The test-mode API verifies it with the shared key in `backend/.test-keys/` and the same issuer
 * (`SUPABASE_URL + /auth/v1`). Env vars set here are inherited by the test workers.
 */
export default function globalSetup(): void {
  const backendDir = path.resolve(import.meta.dirname, '../../backend')
  const token = execFileSync(
    'uv',
    [
      'run',
      '--no-sync',
      'python',
      'scripts/mint_test_token.py',
      E2E_USER.id,
      '--email',
      E2E_USER.email,
      '--ttl-minutes',
      '120',
    ],
    {
      cwd: backendDir,
      env: { ...process.env, ENV: 'test', PYTHONPATH: 'src', SUPABASE_URL: E2E_SUPABASE_URL },
      encoding: 'utf8',
      stdio: ['ignore', 'pipe', 'inherit'],
    },
  ).trim()
  if (token.split('.').length !== 3) throw new Error('mint_test_token.py did not print a JWT')
  process.env[ACCESS_TOKEN_ENV] = token
}
