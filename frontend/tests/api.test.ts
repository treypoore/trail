import { describe, expect, it } from 'vitest'

import { ApiError, apiFetch } from '@/lib/api'
import { resolveApiBaseUrl } from '@/lib/config'

import { jsonResponse, mockFetch } from './test-utils'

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
