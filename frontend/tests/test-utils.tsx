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

export interface RouteRequest {
  url: URL
  method: string
  body: unknown
}
export type RouteHandler = (req: RouteRequest) => Response | Promise<Response>

/**
 * Stubs global fetch with a tiny router keyed by `"METHOD /path"` (query string ignored; read it
 * from `req.url`). Unmatched requests get a 404 error envelope. Returns the fetch mock.
 */
export function routeFetch(routes: Record<string, RouteHandler>) {
  const fetchMock = mockFetch()
  fetchMock.mockImplementation(async (input, init) => {
    const url = new URL(String(input), 'http://localhost')
    const method = init?.method ?? 'GET'
    const handler = routes[`${method} ${url.pathname}`]
    const body = typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined
    if (!handler) {
      return jsonResponse({ error: { code: 'not_found', message: 'Not found' } }, 404)
    }
    return handler({ url, method, body })
  })
  return fetchMock
}

/** Requests the mock received, as `{method, url, body}`. */
export function requestsOf(fetchMock: ReturnType<typeof mockFetch>) {
  return fetchMock.mock.calls.map(([input, init]) => ({
    method: init?.method ?? 'GET',
    url: new URL(String(input), 'http://localhost'),
    body: typeof init?.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined,
  }))
}

/** A body that satisfies `/healthz`, an empty `GET /sources` page and an empty review-stats payload. */
export const OK_ANY = {
  status: 'ok',
  items: [],
  next_cursor: null,
  due_today: 0,
  new_available: 0,
  reviews_7d: 0,
  recall_rate_7d: null,
  streak: 0,
  streak_days: [false, false, false, false, false, false, false],
}
