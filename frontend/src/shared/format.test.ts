import { describe, expect, it } from 'vitest'
import {
  formatNumber,
  formatPnl,
  formatSignedMoney,
  formatSignedPercent,
  formatTime,
  signClass,
  signTone,
} from './format'

describe('shared display formatters', () => {
  it('handles null and fraction limits', () => {
    expect(formatNumber(null)).toBe('--')
    expect(formatNumber(1234.56789, 2)).toBe('1,234.57')
    expect(formatNumber(1234.56789)).toBe('1,234.568')
  })

  it('formats signed values consistently', () => {
    expect(formatSignedMoney(12.3)).toBe('+$12.30')
    expect(formatSignedMoney(-12.3)).toBe('-$12.30')
    expect(formatSignedMoney(0)).toBe('$0.00')
    expect(formatSignedPercent(1.234)).toBe('+1.23%')
    expect(formatPnl(0)).toBe('+$0.00')
    expect(formatPnl(null)).toBe('--')
  })

  it('separates tone defaults for zero values', () => {
    expect(signTone(0)).toBe('positive')
    expect(signTone(0, 'default')).toBe('default')
    expect(signTone(-1)).toBe('negative')
    expect(signTone(null)).toBe('default')
    expect(signClass(0)).toBe('')
    expect(signClass(-1)).toBe('negative')
  })

  it('formats timestamps with a fallback for invalid input', () => {
    expect(formatTime(null)).toBe('-')
    expect(formatTime('not-a-date')).toBe('not-a-date')
    expect(formatTime('2026-12-23T12:00:00Z')).not.toBe('-')
  })
})
