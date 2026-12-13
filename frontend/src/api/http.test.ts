import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, planTrip, searchPlaces } from './client'
import type { PlanRequest } from './types'

/** Every request gets this response; the calls are kept for assertions. */
function respond(body: string, init: ResponseInit) {
  const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(new Response(body, init)))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const json = (value: unknown, status = 200, headers: Record<string, string> = {}) =>
  respond(JSON.stringify(value), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  })

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  const error: unknown = await promise.then(
    () => null,
    (e: unknown) => e,
  )
  expect(error).toBeInstanceOf(ApiError)
  return error as ApiError
}

const request = { load_lb: 35000 } as PlanRequest

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('requests to the API', () => {
  it('encodes the place query and returns the results', async () => {
    const fetchMock = json({
      results: [{ label: 'Dallas, TX', lat: 32.8, lon: -96.8, kind: 'Geography' }],
    })
    const places = await searchPlaces('fort worth & co')
    expect(places.map((p) => p.label)).toEqual(['Dallas, TX'])
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/geocode?q=fort%20worth%20%26%20co')
  })

  it('posts the trip as JSON', async () => {
    const fetchMock = json({ routes: [] })
    await planTrip(request)
    const init = fetchMock.mock.calls[0]?.[1] ?? {}
    expect(init.method).toBe('POST')
    expect(init.body).toBe(JSON.stringify(request))
    expect(init.headers).toMatchObject({
      Accept: 'application/json',
      'Content-Type': 'application/json',
    })
  })
})

describe('error responses', () => {
  it('turns validation errors into field messages', async () => {
    json({ origin: { lat: ['Out of range.'] }, load_lb: ['Too heavy.'] }, 400)
    const error = await failure(planTrip(request))
    expect(error.status).toBe(400)
    expect(error.fields).toEqual({ 'origin.lat': 'Out of range.', load_lb: 'Too heavy.' })
    expect(error.message).toBe('Out of range.')
  })

  it("uses the API's detail when there is one", async () => {
    json({ detail: 'No truck route between these places.', source: 'tomtom' }, 422)
    const error = await failure(planTrip(request))
    expect(error.message).toBe('No truck route between these places.')
    expect(error.fields).toEqual({})
  })

  it('falls back to the status for a non-JSON body', async () => {
    respond('<html>Bad Gateway</html>', { status: 502 })
    const error = await failure(planTrip(request))
    expect(error.message).toBe('The server is not responding (502). Try again in a moment.')
  })

  it('says how long to wait after a 429', async () => {
    json({ detail: 'Request was throttled.' }, 429, { 'Retry-After': '42' })
    const error = await failure(searchPlaces('denver'))
    expect(error.status).toBe(429)
    expect(error.message).toBe('Too many requests from this browser. Try again in 42 s.')
  })
})
