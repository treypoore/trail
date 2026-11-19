import { readFileSync } from 'node:fs'
import path from 'node:path'

import { describe, expect, it } from 'vitest'

import { apiUrlFromOutputs, resolveApiBaseUrl } from '@/lib/config'

const repoRoot = path.resolve(import.meta.dirname, '../..')

describe('apiUrlFromOutputs', () => {
  it('reads custom.apiUrl from the Amplify outputs file', () => {
    expect(
      apiUrlFromOutputs({
        custom: { apiUrl: ' https://abc.execute-api.us-east-2.amazonaws.com/ ' },
      }),
    ).toBe('https://abc.execute-api.us-east-2.amazonaws.com/')
  })

  it('tolerates a missing or malformed file', () => {
    expect(apiUrlFromOutputs(undefined)).toBeUndefined()
    expect(apiUrlFromOutputs({})).toBeUndefined()
    expect(apiUrlFromOutputs({ custom: { apiUrl: 42 } })).toBeUndefined()
    expect(apiUrlFromOutputs({ custom: { apiUrl: '  ' } })).toBeUndefined()
  })
})

describe('resolveApiBaseUrl precedence', () => {
  it('prefers amplify outputs over VITE_API_BASE_URL', () => {
    expect(resolveApiBaseUrl('http://localhost:8001', 'https://prod.example.com/')).toBe(
      'https://prod.example.com',
    )
  })

  it('falls back to VITE_API_BASE_URL, then to the local API', () => {
    expect(resolveApiBaseUrl('http://localhost:8001/', undefined)).toBe('http://localhost:8001')
    expect(resolveApiBaseUrl(undefined, undefined)).toBe('http://localhost:8000')
  })
})

describe('CSP compatibility (SECURITY section 5)', () => {
  it('index.html has no inline script or handler, so script-src can stay on self', () => {
    const html = readFileSync(path.join(repoRoot, 'frontend/index.html'), 'utf8')
    const inline = [...html.matchAll(/<script\b([^>]*)>/gi)].filter(
      (m) => !/\bsrc=/.test(m[1] ?? ''),
    )
    expect(inline).toHaveLength(0)
    expect(html).not.toMatch(/\son[a-z]+\s*=/i)
  })

  it('customHttp.yml ships a CSP that allows the API and Supabase and forbids framing', () => {
    const yml = readFileSync(path.join(repoRoot, 'customHttp.yml'), 'utf8')
    expect(yml).toContain("frame-ancestors 'none'")
    expect(yml).toContain("script-src 'self'")
    expect(yml).toContain('https://*.execute-api.us-east-2.amazonaws.com')
    expect(yml).toContain('https://*.supabase.co')
    expect(yml).not.toMatch(/script-src[^;]*unsafe-(inline|eval)/)
  })
})
