import { describe, expect, it } from 'vitest'

import { ApiError, apiFetch, apiFetchBlob } from '@/lib/api'
import { resolveApiBaseUrl } from '@/lib/config'

import { fakeAuth, makeSession, primeSession } from './mocks/supabase'
import { jsonResponse, mockFetch } from './test-utils'

const authHeader = (call: Parameters<typeof fetch>) =>
  new Headers(call[1]?.headers).get('Authorization')

describe('resolveApiBaseUrl', () => {
  it('defaults to the local API', () => {
    expect(resolveApiBaseUrl(undefined)).toBe('http://localhost:8000')
    expect(resolveApiBaseUrl('  ')).toBe('http://localhost:8000')
  })

  it('strips trailing slashes', () => {
    expect(resolveApiBaseUrl('https://api.example.com//')).toBe('https://api.example.com')
  })
})

describe('apiFetch', () => {
  it('returns parsed JSON on success and sends JSON headers', async () => {
    const fetchMock = mockFetch()
    fetchMock.mockResolvedValueOnce(jsonResponse({ status: 'ok' }))

    await expect(apiFetch('/healthz')).resolves.toEqual({ status: 'ok' })

    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe('http://localhost:8000/healthz')
    expect(new Headers(init?.headers).get('Accept')).toBe('application/json')
  })

  it('serializes a body as JSON', async () => {
    const fetchMock = mockFetch()
    fetchMock.mockResolvedValueOnce(jsonResponse({ id: '1' }, 201))

    await apiFetch('/things', { method: 'POST', body: { name: 'x' } })

    const init = fetchMock.mock.calls[0]![1]
    expect(init?.body).toBe('{"name":"x"}')
    expect(new Headers(init?.headers).get('Content-Type')).toBe('application/json')
  })

  it('maps the error envelope to ApiError', async () => {
    mockFetch().mockResolvedValueOnce(
      jsonResponse({ error: { code: 'not_found', message: 'Source not found.' } }, 404),
    )

    const error = await apiFetch('/sources/x').catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 404, code: 'not_found', message: 'Source not found.' })
  })

  it('never surfaces a raw non-envelope error body', async () => {
    mockFetch().mockResolvedValueOnce(new Response('<html>Traceback ...</html>', { status: 502 }))

    const error = await apiFetch('/healthz').catch((e: unknown) => e)
    expect(error).toMatchObject({
      status: 502,
      code: 'http_error',
      message: 'Request failed (502).',
    })
  })

  it('reports network failures as network_error', async () => {
    mockFetch().mockRejectedValueOnce(new TypeError('Failed to fetch'))

    const error = await apiFetch('/healthz').catch((e: unknown) => e)
    expect(error).toMatchObject({ status: 0, code: 'network_error' })
  })

  it('returns undefined for 204', async () => {
    mockFetch().mockResolvedValueOnce(new Response(null, { status: 204 }))
    await expect(apiFetch('/me', { method: 'DELETE' })).resolves.toBeUndefined()
  })
})

describe('apiFetch auth', () => {
  it('attaches the Supabase access token as a bearer header', async () => {
    primeSession(makeSession({ accessToken: 'tok-a' }))
    const fetchMock = mockFetch()
    fetchMock.mockResolvedValueOnce(jsonResponse({ id: 'user-a' }))

    await apiFetch('/api/v1/me')

    expect(authHeader(fetchMock.mock.calls[0]!)).toBe('Bearer tok-a')
  })

  it('never sends the token when auth is false (health check)', async () => {
    primeSession(makeSession({ accessToken: 'tok-a' }))
    const fetchMock = mockFetch()
    fetchMock.mockResolvedValueOnce(jsonResponse({ status: 'ok' }))

    await apiFetch('/healthz', { auth: false })

    expect(authHeader(fetchMock.mock.calls[0]!)).toBeNull()
    expect(fakeAuth.getSession).not.toHaveBeenCalled()
  })

  it('on 401 refreshes the session once and retries with the new token', async () => {
    primeSession(makeSession({ accessToken: 'stale' }))
    const fresh = makeSession({ accessToken: 'fresh' })
    fakeAuth.refreshSession.mockResolvedValueOnce({
      data: { session: fresh, user: fresh.user },
      error: null,
    })
    const fetchMock = mockFetch()
    fetchMock
      .mockResolvedValueOnce(jsonResponse({ error: { code: 'unauthorized', message: 'x' } }, 401))
      .mockResolvedValueOnce(jsonResponse({ id: 'user-a' }))

    await expect(apiFetch('/api/v1/me')).resolves.toEqual({ id: 'user-a' })

    expect(fakeAuth.refreshSession).toHaveBeenCalledTimes(1)
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(authHeader(fetchMock.mock.calls[0]!)).toBe('Bearer stale')
    expect(authHeader(fetchMock.mock.calls[1]!)).toBe('Bearer fresh')
    expect(fakeAuth.signOut).not.toHaveBeenCalled()
  })

  it('signs out locally when the retry is still 401', async () => {
    primeSession(makeSession({ accessToken: 'stale' }))
    const fresh = makeSession({ accessToken: 'fresh' })
    fakeAuth.refreshSession.mockResolvedValueOnce({
      data: { session: fresh, user: fresh.user },
      error: null,
    })
    const fetchMock = mockFetch()
    fetchMock.mockImplementation(async () =>
      jsonResponse({ error: { code: 'unauthorized', message: 'Invalid token.' } }, 401),
    )

    const error = await apiFetch('/api/v1/me').catch((e: unknown) => e)

    expect(error).toMatchObject({ status: 401, code: 'unauthorized' })
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(fakeAuth.refreshSession).toHaveBeenCalledTimes(1)
    expect(fakeAuth.signOut).toHaveBeenCalledWith({ scope: 'local' })
  })

  it('signs out without retrying when the refresh itself fails', async () => {
    primeSession(makeSession({ accessToken: 'stale' }))
    const fetchMock = mockFetch()
    fetchMock.mockResolvedValueOnce(
      jsonResponse({ error: { code: 'unauthorized', message: 'x' } }, 401),
    )

    await expect(apiFetch('/api/v1/me')).rejects.toMatchObject({ status: 401 })

    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fakeAuth.signOut).toHaveBeenCalledWith({ scope: 'local' })
  })

  it('shares one refresh between concurrent 401s', async () => {
    primeSession(makeSession({ accessToken: 'stale' }))
    const fresh = makeSession({ accessToken: 'fresh' })
    fakeAuth.refreshSession.mockResolvedValue({
      data: { session: fresh, user: fresh.user },
      error: null,
    })
    mockFetch().mockImplementation(async (_url, init) =>
      new Headers(init?.headers).get('Authorization') === 'Bearer fresh'
        ? jsonResponse({ ok: true })
        : jsonResponse({ error: { code: 'unauthorized', message: 'x' } }, 401),
    )

    await Promise.all([apiFetch('/api/v1/a'), apiFetch('/api/v1/b')])

    expect(fakeAuth.refreshSession).toHaveBeenCalledTimes(1)
  })

  it('does not refresh on other errors (403/404)', async () => {
    primeSession(makeSession())
    mockFetch().mockResolvedValueOnce(
      jsonResponse({ error: { code: 'not_found', message: 'Not found.' } }, 404),
    )
    await expect(apiFetch('/api/v1/sources/x')).rejects.toMatchObject({ status: 404 })
    expect(fakeAuth.refreshSession).not.toHaveBeenCalled()
  })
})

describe('apiFetchBlob', () => {
  it('returns the body as a Blob with the bearer token', async () => {
    primeSession(makeSession({ accessToken: 'tok-a' }))
    const fetchMock = mockFetch()
    fetchMock.mockResolvedValueOnce(jsonResponse({ sources: [] }))

    const blob = await apiFetchBlob('/api/v1/me/export')

    expect(await blob.text()).toBe('{"sources":[]}')
    expect(authHeader(fetchMock.mock.calls[0]!)).toBe('Bearer tok-a')
  })

  it('maps error envelopes to ApiError', async () => {
    mockFetch().mockResolvedValueOnce(
      jsonResponse({ error: { code: 'internal_error', message: 'Export failed.' } }, 500),
    )
    await expect(apiFetchBlob('/api/v1/me/export')).rejects.toBeInstanceOf(ApiError)
  })
})
