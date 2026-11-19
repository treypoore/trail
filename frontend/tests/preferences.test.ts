import { describe, expect, it } from 'vitest'

import {
  listTimeZones,
  retentionToPercent,
  validateDailyLimit,
} from '@/features/settings/preferences'

describe('settings preferences helpers', () => {
  it('validates the daily new-card limit against the DB range', () => {
    expect(validateDailyLimit('0')).toBeNull()
    expect(validateDailyLimit('200')).toBeNull()
    expect(validateDailyLimit('201')).toMatch(/0 to 200/)
    expect(validateDailyLimit('')).toMatch(/Enter/)
    expect(validateDailyLimit('2.5')).toMatch(/whole number/)
    expect(validateDailyLimit('-1')).toMatch(/whole number/)
  })

  it('normalizes retention to a clamped integer percent', () => {
    expect(retentionToPercent(0.9)).toBe(90)
    expect(retentionToPercent('0.85')).toBe(85)
    expect(retentionToPercent(0.29 + 0.6)).toBe(89)
    expect(retentionToPercent(0.5)).toBe(70)
    expect(retentionToPercent(0.99)).toBe(97)
    expect(retentionToPercent('nope')).toBe(90)
  })

  it('lists IANA zones and always includes the saved zone', () => {
    const zones = listTimeZones(['Mars/Olympus_Mons'])
    expect(zones).toContain('America/New_York')
    expect(zones).toContain('UTC')
    expect(zones).toContain('Mars/Olympus_Mons')
    expect(new Set(zones).size).toBe(zones.length)
  })
})
