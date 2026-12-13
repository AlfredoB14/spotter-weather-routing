import { describe, expect, it } from 'vitest'

import type { PlaceMatch } from '../api/types'
import {
  defaultDeparture,
  distanceMi,
  errorsFromApi,
  initialValues,
  parseLoad,
  parseLocalInput,
  toLocalInput,
  toPlanRequest,
  validateTrip,
  type TripFormValues,
} from './tripForm'

const DALLAS: PlaceMatch = { label: 'Dallas, TX', lat: 32.7767, lon: -96.797, kind: 'Geography' }
const CHICAGO: PlaceMatch = { label: 'Chicago, IL', lat: 41.8781, lon: -87.6298, kind: 'Geography' }
const NOW = new Date(2026, 11, 12, 14, 37) // local time

function valid(overrides: Partial<TripFormValues> = {}): TripFormValues {
  return {
    origin: DALLAS,
    destination: CHICAGO,
    departure: '2026-12-12T15:00',
    loadLb: '35000',
    hos: true,
    ...overrides,
  }
}

describe('local date inputs', () => {
  it('round-trips a local time to the minute', () => {
    const date = new Date(2026, 0, 5, 7, 9)
    expect(toLocalInput(date)).toBe('2026-01-05T07:09')
    expect(parseLocalInput('2026-01-05T07:09')?.getTime()).toBe(date.getTime())
  })

  it('rejects malformed and impossible dates', () => {
    expect(parseLocalInput('')).toBeNull()
    expect(parseLocalInput('2026-12-12 15:00')).toBeNull()
    expect(parseLocalInput('2026-02-30T10:00')).toBeNull()
  })

  it('defaults to the next full hour', () => {
    expect(defaultDeparture(NOW)).toBe('2026-12-12T15:00')
    expect(defaultDeparture(new Date(2026, 11, 31, 23, 0))).toBe('2027-01-01T00:00')
  })

  it('starts with an empty route and a valid departure', () => {
    const values = initialValues(NOW)
    expect(values.origin).toBeNull()
    expect(validateTrip({ ...values, origin: DALLAS, destination: CHICAGO }, NOW)).toEqual({})
  })
})

describe('parseLoad', () => {
  it.each([
    ['35000', 35000],
    ['35,000', 35000],
    [' 0 ', 0],
    ['1250.5', 1250.5],
  ])('reads %j', (input, expected) => {
    expect(parseLoad(input)).toBe(expected)
  })

  it.each(['', '-5', 'abc', '3e4', '1.'])('rejects %j', (input) => {
    expect(parseLoad(input)).toBeNull()
  })
})

describe('validateTrip', () => {
  it('accepts a complete trip', () => {
    expect(validateTrip(valid(), NOW)).toEqual({})
  })

  it('needs both places from the list', () => {
    expect(validateTrip(valid({ origin: null, destination: null }), NOW)).toEqual({
      origin: 'Choose a place from the list.',
      destination: 'Choose a place from the list.',
    })
  })

  it('rejects the same place twice', () => {
    const nearby = { ...DALLAS, lat: DALLAS.lat + 0.001 }
    expect(validateTrip(valid({ destination: nearby }), NOW).destination).toMatch(/different/)
  })

  it.each([
    ['2026-12-12T13:37', undefined],
    ['2026-12-12T13:36', 'Departure can be at most 1 hour in the past.'],
    ['2026-12-19T14:37', undefined],
    ['2026-12-19T14:38', 'Departure must be within the next 7 days.'],
    ['', 'Pick a departure date and time.'],
  ])('departure %s', (departure, message) => {
    expect(validateTrip(valid({ departure }), NOW).departure).toBe(message)
  })

  it.each([
    ['0', undefined],
    ['80000', undefined],
    ['80001', 'Cargo can be at most 80,000 lb.'],
    ['', 'Enter the cargo weight.'],
    ['heavy', 'Enter a weight in pounds, e.g. 35000.'],
  ])('load %j', (loadLb, message) => {
    expect(validateTrip(valid({ loadLb }), NOW).loadLb).toBe(message)
  })
})

describe('toPlanRequest', () => {
  it('sends UTC time, numbers and plain places', () => {
    const request = toPlanRequest(valid({ loadLb: '42,000', hos: false }))
    expect(request).toEqual({
      origin: { lat: 32.7767, lon: -96.797, label: 'Dallas, TX' },
      destination: { lat: 41.8781, lon: -87.6298, label: 'Chicago, IL' },
      departure_at: new Date(2026, 11, 12, 15, 0).toISOString(),
      load_lb: 42000,
      hos: false,
    })
    expect(request.departure_at).toMatch(/Z$/)
  })

  it('refuses invalid values', () => {
    expect(() => toPlanRequest(valid({ origin: null }))).toThrow()
  })
})

describe('errorsFromApi', () => {
  it('maps API paths to form fields, first message wins', () => {
    expect(
      errorsFromApi({
        'origin.lat': 'Out of range.',
        'origin.lon': 'Also out of range.',
        departure_at: 'Too late.',
        load_lb: 'Too heavy.',
        non_field_errors: 'Ignored.',
      }),
    ).toEqual({ origin: 'Out of range.', departure: 'Too late.', loadLb: 'Too heavy.' })
  })
})

describe('distanceMi', () => {
  it('matches the backend haversine (trips.domain.geometry)', () => {
    expect(distanceMi(DALLAS, CHICAGO)).toBeCloseTo(804.649, 2)
  })
})
