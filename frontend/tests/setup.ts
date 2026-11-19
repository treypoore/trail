import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'

import { resetFakeAuth } from './mocks/supabase'

// Every test talks to an in-memory Supabase auth fake, never the network.
vi.mock('@/lib/supabase', async () => (await import('./mocks/supabase')).supabaseModuleMock)

beforeEach(() => {
  resetFakeAuth()
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.unstubAllEnvs()
  vi.restoreAllMocks()
})
