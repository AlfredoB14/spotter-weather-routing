import { describe, expect, it } from 'vitest'

import { formatDateTime, formatDuration, formatMiles, formatPounds, timeZoneName } from './format'

describe('formatDuration', () => {
  it.each([
    [0, '0 min'],
    [29, '0 min'],
    [30, '1 min'],
    [45 * 60, '45 min'],
    [3600, '1 h'],
    [15 * 3600 + 20 * 60, '15 h 20 min'],
    [3600 * 2 - 10, '2 h'],
  ])('%i s → %s', (seconds, text) => {
    expect(formatDuration(seconds)).toBe(text)
  })
})

describe('formatMiles and formatPounds', () => {
  it('rounds long distances and keeps a decimal on short ones', () => {
    expect(formatMiles(925.4)).toBe('925 mi')
    expect(formatMiles(1234.6)).toBe('1,235 mi')
    expect(formatMiles(3.26)).toBe('3.3 mi')
  })

  it('groups thousands', () => {
    expect(formatPounds(68000)).toBe('68,000 lb')
  })
})

describe('dates', () => {
  const moment = '2026-12-12T21:05:00Z'

  it('formats in the given time zone with its short name', () => {
    expect(formatDateTime(moment, 'America/Chicago')).toBe('Sat, Dec 12, 3:05 PM CST')
    expect(formatDateTime(moment, 'America/Denver')).toBe('Sat, Dec 12, 2:05 PM MST')
  })

  it('names the zone at that moment', () => {
    expect(timeZoneName(new Date(moment), 'America/New_York')).toBe('EST')
    expect(timeZoneName(new Date('2026-07-01T12:00:00Z'), 'America/New_York')).toBe('EDT')
  })
})
