/** Ranges mirror the `app.users` CHECK constraints (ARCHITECTURE §4). */
export const DAILY_LIMIT_MIN = 0
export const DAILY_LIMIT_MAX = 200
export const RETENTION_MIN_PCT = 70
export const RETENTION_MAX_PCT = 97

const FALLBACK_ZONE = 'UTC'

export function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || FALLBACK_ZONE
  } catch {
    return FALLBACK_ZONE
  }
}

/** All IANA zones the browser knows, plus any `extra` (the saved and device zones) so they always appear. */
export function listTimeZones(extra: readonly string[] = []): string[] {
  let zones: string[]
  try {
    zones = Intl.supportedValuesOf('timeZone')
  } catch {
    zones = []
  }
  const set = new Set([...zones, FALLBACK_ZONE, ...extra.filter(Boolean)])
  return [...set].sort((a, b) => a.localeCompare(b))
}

/**
 * The API may serialize `numeric(3,2)` as a string ("0.90"); normalize either form to an integer
 * percent so the slider never drifts on floating-point noise.
 */
export function retentionToPercent(value: number | string): number {
  const pct = Math.round(Number(value) * 100)
  if (!Number.isFinite(pct)) return 90
  return Math.min(RETENTION_MAX_PCT, Math.max(RETENTION_MIN_PCT, pct))
}

/** Returns a friendly message, or null when the value is a whole number in range. */
export function validateDailyLimit(raw: string): string | null {
  const trimmed = raw.trim()
  if (trimmed === '') return 'Enter how many new cards you want per day.'
  if (!/^\d+$/.test(trimmed)) return 'Use a whole number, like 20.'
  const n = Number(trimmed)
  if (n < DAILY_LIMIT_MIN || n > DAILY_LIMIT_MAX) {
    return `Choose a number from ${DAILY_LIMIT_MIN} to ${DAILY_LIMIT_MAX}.`
  }
  return null
}
