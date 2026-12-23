import { describe, expect, it } from 'vitest'
import { formatHoldingDuration, formatHoldingDurationShort } from './duration'

const base = new Date('2026-12-21T13:28:11.000Z').getTime()

describe('formatHoldingDuration', () => {
  it('formats multi-day durations', () => {
    const now = base + ((1 * 86400) + (2 * 3600) + (3 * 60)) * 1000
    expect(formatHoldingDuration('2026-12-21T13:28:11.000Z', now)).toBe('1天 2小时 3分')
  })

  it('formats hour-level durations with seconds', () => {
    const now = base + ((2 * 3600) + (5 * 60) + 7) * 1000
    expect(formatHoldingDuration('2026-12-21T13:28:11.000Z', now)).toBe('2小时 5分 7秒')
  })

  it('formats minute-level durations', () => {
    const now = base + (4 * 60 + 9) * 1000
    expect(formatHoldingDuration('2026-12-21T13:28:11.000Z', now)).toBe('4分 9秒')
  })

  it('returns null for missing or invalid timestamps', () => {
    expect(formatHoldingDuration(null, base)).toBeNull()
    expect(formatHoldingDuration('bad-date', base)).toBeNull()
    expect(formatHoldingDurationShort(undefined, base)).toBe('--')
  })
})
