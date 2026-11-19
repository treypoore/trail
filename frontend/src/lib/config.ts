/**
 * Public runtime config, resolved once.
 *
 * The API base URL comes from, in order:
 *  1. `src/amplify_outputs.json` -> `custom.apiUrl`. Amplify writes this file at build time
 *     (`ampx pipeline-deploy --outputs-out-dir frontend/src`). It is git-ignored and absent in
 *     local dev, unit tests and the e2e stack, which is why it is loaded with `import.meta.glob`
 *     (an empty result, not a build error, when the file does not exist).
 *  2. `VITE_API_BASE_URL` (local dev and the e2e stack).
 *  3. `http://localhost:8000`.
 * The deployed API URL is never hard-coded.
 */
const DEFAULT_API_BASE_URL = 'http://localhost:8000'

type AmplifyOutputs = { custom?: { apiUrl?: unknown } }

const amplifyOutputModules = import.meta.glob<AmplifyOutputs>('../amplify_outputs.json', {
  eager: true,
  import: 'default',
})

/** `custom.apiUrl` from the generated outputs file, or undefined when absent or malformed. */
export function apiUrlFromOutputs(outputs: AmplifyOutputs | undefined): string | undefined {
  const url = outputs?.custom?.apiUrl
  return typeof url === 'string' && url.trim() ? url.trim() : undefined
}

export function resolveApiBaseUrl(raw: string | undefined, fromOutputs?: string): string {
  const value = fromOutputs?.trim() || raw?.trim() || DEFAULT_API_BASE_URL
  return value.replace(/\/+$/, '')
}

export const config = {
  apiBaseUrl: resolveApiBaseUrl(
    import.meta.env.VITE_API_BASE_URL,
    apiUrlFromOutputs(Object.values(amplifyOutputModules)[0]),
  ),
} as const

/** Google sign-in needs Google Cloud console setup, so it is off unless explicitly enabled (D5). */
export function isGoogleEnabled(): boolean {
  return import.meta.env.VITE_ENABLE_GOOGLE === 'true'
}
