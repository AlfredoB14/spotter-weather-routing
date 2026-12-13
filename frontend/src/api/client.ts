import type { PlaceMatch, PlanRequest, PlanResponse } from './types'

export class ApiError extends Error {
  readonly status: number
  /** Field errors from a 400 response, keyed by dotted path (`origin.lat`). */
  readonly fields: Record<string, string>

  constructor(status: number, message: string, fields: Record<string, string> = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.fields = fields
  }
}

/** Flattens DRF validation errors (`{origin: {lat: ["..."]}}`) to `{"origin.lat": "..."}`. */
export function flattenFieldErrors(body: unknown, prefix = ''): Record<string, string> {
  if (body === null || typeof body !== 'object' || Array.isArray(body)) return {}
  const out: Record<string, string> = {}
  for (const [key, value] of Object.entries(body)) {
    const path = prefix ? `${prefix}.${key}` : key
    if (Array.isArray(value)) {
      const first = value.find((v): v is string => typeof v === 'string')
      if (first) out[path] = first
    } else if (typeof value === 'string' && key !== 'detail' && key !== 'source') {
      out[path] = value
    } else {
      Object.assign(out, flattenFieldErrors(value, path))
    }
  }
  return out
}

/** Message for an error response without a JSON `detail` (proxy errors, HTML pages). */
export function fallbackMessage(status: number): string {
  if (status >= 500) return `The server is not responding (${status}). Try again in a moment.`
  return `The request failed (${status}).`
}

/** For a 429 from the API's per-client limits; `Retry-After` is in seconds. */
export function rateLimitMessage(retryAfter: string | null): string {
  const seconds = Number(retryAfter)
  const wait =
    retryAfter && Number.isFinite(seconds) && seconds > 0 ? `${Math.ceil(seconds)} s` : 'a minute'
  return `Too many requests from this browser. Try again in ${wait}.`
}

export async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { Accept: 'application/json', ...init?.headers },
  })
  if (response.status === 429) {
    throw new ApiError(429, rateLimitMessage(response.headers.get('Retry-After')), {})
  }
  if (!response.ok) {
    let message = fallbackMessage(response.status)
    let fields: Record<string, string> = {}
    try {
      const body = (await response.json()) as { detail?: string }
      fields = flattenFieldErrors(body)
      message = body.detail ?? Object.values(fields)[0] ?? message
    } catch {
      // Non-JSON error body: keep the status text.
    }
    throw new ApiError(response.status, message, fields)
  }
  return (await response.json()) as T
}

export interface Health {
  status: 'ok'
}

export const fetchHealth = () => getJson<Health>('/api/health')

export async function searchPlaces(query: string, signal?: AbortSignal): Promise<PlaceMatch[]> {
  const body = await getJson<{ results: PlaceMatch[] }>(
    `/api/geocode?q=${encodeURIComponent(query)}`,
    { signal },
  )
  return body.results
}

export const planTrip = (request: PlanRequest) =>
  getJson<PlanResponse>('/api/trips/plan', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  })
