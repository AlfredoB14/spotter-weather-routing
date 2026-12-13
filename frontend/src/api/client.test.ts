import { describe, expect, it } from 'vitest'

import { fallbackMessage, flattenFieldErrors, rateLimitMessage } from './client'

describe('flattenFieldErrors', () => {
  it('keeps the first message per field', () => {
    expect(flattenFieldErrors({ load_lb: ['Too heavy.', 'Other.'] })).toEqual({
      load_lb: 'Too heavy.',
    })
  })

  it('flattens nested serializers with dotted paths', () => {
    expect(
      flattenFieldErrors({ origin: { lat: ['Out of range.'] }, destination: 'Same place.' }),
    ).toEqual({ 'origin.lat': 'Out of range.', destination: 'Same place.' })
  })

  it('ignores the generic error keys and non-objects', () => {
    expect(flattenFieldErrors({ detail: 'Rate limit.', source: 'TomTom' })).toEqual({})
    expect(flattenFieldErrors(null)).toEqual({})
    expect(flattenFieldErrors(['x'])).toEqual({})
  })
})

describe('fallbackMessage', () => {
  it('explains server and proxy failures', () => {
    expect(fallbackMessage(502)).toBe('The server is not responding (502). Try again in a moment.')
    expect(fallbackMessage(404)).toBe('The request failed (404).')
  })
})

describe('rateLimitMessage', () => {
  it.each([
    ['37', 'Too many requests from this browser. Try again in 37 s.'],
    ['0.2', 'Too many requests from this browser. Try again in 1 s.'],
    [null, 'Too many requests from this browser. Try again in a minute.'],
    ['soon', 'Too many requests from this browser. Try again in a minute.'],
  ])('Retry-After %s', (header, text) => {
    expect(rateLimitMessage(header)).toBe(text)
  })
})
