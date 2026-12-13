/** Form state, validation and request building for the trip planner (no React here). */
import type { PlaceMatch, PlanRequest } from '../api/types'

export const MAX_LOAD_LB = 80_000
/** Tractor plus empty trailer; the API adds it to the cargo for the gross weight. */
export const TRUCK_TARE_LB = 33_000
export const FEDERAL_GROSS_LIMIT_LB = 80_000
const MAX_PAST_MS = 60 * 60 * 1000
const MAX_AHEAD_MS = 7 * 24 * 60 * 60 * 1000
const MIN_TRIP_MI = 0.5

export interface TripFormValues {
  origin: PlaceMatch | null
  destination: PlaceMatch | null
  /** `datetime-local` value in the browser's time zone, e.g. `2026-12-12T21:00`. */
  departure: string
  /** Cargo weight as typed, so the field can be empty while editing. */
  loadLb: string
  hos: boolean
}

export type TripField = 'origin' | 'destination' | 'departure' | 'loadLb'
export type TripErrors = Partial<Record<TripField, string>>

const pad = (n: number) => String(n).padStart(2, '0')

/** Formats a date for a `datetime-local` input, in local time, to the minute. */
export function toLocalInput(date: Date): string {
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    `T${pad(date.getHours())}:${pad(date.getMinutes())}`
  )
}

/** Parses a `datetime-local` value as local time; `null` when empty or malformed. */
export function parseLocalInput(value: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value)
  if (!match) return null
  const [year, month, day, hour, minute] = match.slice(1).map(Number) as [
    number,
    number,
    number,
    number,
    number,
  ]
  const date = new Date(year, month - 1, day, hour, minute)
  // Rejects impossible dates such as Feb 30, which Date would roll over.
  return date.getMonth() === month - 1 && date.getDate() === day ? date : null
}

/** The next full hour, a sensible default that is always valid. */
export function defaultDeparture(now: Date): string {
  const next = new Date(now)
  next.setMinutes(0, 0, 0)
  next.setHours(next.getHours() + 1)
  return toLocalInput(next)
}

export function initialValues(now: Date): TripFormValues {
  return {
    origin: null,
    destination: null,
    departure: defaultDeparture(now),
    loadLb: '35000',
    hos: true,
  }
}

export function distanceMi(a: { lat: number; lon: number }, b: { lat: number; lon: number }) {
  const rad = Math.PI / 180
  const dLat = (b.lat - a.lat) * rad
  const dLon = (b.lon - a.lon) * rad
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLon / 2) ** 2
  return 2 * 3958.7613 * Math.asin(Math.min(1, Math.sqrt(h)))
}

/** Parses the cargo field: digits with optional thousands separators. */
export function parseLoad(value: string): number | null {
  const cleaned = value.replace(/[,\s]/g, '')
  if (!/^\d+(\.\d+)?$/.test(cleaned)) return null
  return Number(cleaned)
}

export function validateTrip(values: TripFormValues, now: Date): TripErrors {
  const errors: TripErrors = {}
  if (!values.origin) errors.origin = 'Choose a place from the list.'
  if (!values.destination) errors.destination = 'Choose a place from the list.'
  else if (values.origin && distanceMi(values.origin, values.destination) < MIN_TRIP_MI)
    errors.destination = 'Origin and destination must be different places.'

  const departure = parseLocalInput(values.departure)
  if (!departure) errors.departure = 'Pick a departure date and time.'
  else if (departure.getTime() < now.getTime() - MAX_PAST_MS)
    errors.departure = 'Departure can be at most 1 hour in the past.'
  else if (departure.getTime() > now.getTime() + MAX_AHEAD_MS)
    errors.departure = 'Departure must be within the next 7 days.'

  const load = parseLoad(values.loadLb)
  if (values.loadLb.trim() === '') errors.loadLb = 'Enter the cargo weight.'
  else if (load === null) errors.loadLb = 'Enter a weight in pounds, e.g. 35000.'
  else if (load > MAX_LOAD_LB) errors.loadLb = 'Cargo can be at most 80,000 lb.'
  return errors
}

/** Builds the API request. Call only after `validateTrip` returned no errors. */
export function toPlanRequest(values: TripFormValues): PlanRequest {
  const { origin, destination } = values
  const departure = parseLocalInput(values.departure)
  const load = parseLoad(values.loadLb)
  if (!origin || !destination || !departure || load === null) {
    throw new Error('toPlanRequest needs valid form values')
  }
  const place = (p: PlaceMatch) => ({ lat: p.lat, lon: p.lon, label: p.label })
  return {
    origin: place(origin),
    destination: place(destination),
    departure_at: departure.toISOString(),
    load_lb: load,
    hos: values.hos,
  }
}

const API_FIELDS: Record<string, TripField> = {
  origin: 'origin',
  destination: 'destination',
  departure_at: 'departure',
  load_lb: 'loadLb',
}

/** Maps API validation errors (`origin.lat`, `load_lb`, …) onto form fields. */
export function errorsFromApi(fields: Record<string, string>): TripErrors {
  const errors: TripErrors = {}
  for (const [path, message] of Object.entries(fields)) {
    const field = API_FIELDS[path.split('.')[0] ?? '']
    if (field && !errors[field]) errors[field] = message
  }
  return errors
}
