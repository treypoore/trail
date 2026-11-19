import type { Session } from '@supabase/supabase-js'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { vi } from 'vitest'

import { AuthProvider } from '@/features/auth/AuthProvider'
import { routes } from '@/router'

import { makeSession, primeSession } from './mocks/supabase'

interface RenderAppOptions {
  /** Signed-in session to start with; `null` renders a signed-out visitor. Default: signed in. */
  session?: Session | null
}

export function renderApp(initialPath = '/', { session = makeSession() }: RenderAppOptions = {}) {
  primeSession(session)
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity }, mutations: { retry: false } },
  })
  const router = createMemoryRouter(routes, { initialEntries: [initialPath] })
  const utils = render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <RouterProvider router={router} />
      </AuthProvider>
    </QueryClientProvider>,
  )
  return { ...utils, router, queryClient }
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

/** Stubs global fetch; returns the mock so tests can queue responses. */
export function mockFetch() {
  const fetchMock = vi.fn<typeof fetch>()
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

/** Path + method of a fetch call, for routing-style assertions. */
export function callInfo(call: Parameters<typeof fetch>) {
  const [url, init] = call
  return {
    url: String(url),
    method: init?.method ?? 'GET',
    headers: new Headers(init?.headers),
    body: init?.body,
  }
}
