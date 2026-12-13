/**
 * Where each truck is at a given time, and the weather grid at that time.
 * Pure functions: the slider and the play loop call them every frame.
 */
import type { Checkpoint, IntervalKey, PlannedRoute } from '../api/types'
import { pointAtMile, type LonLat } from './mapData'
import { RISK_LEVELS, RISK_META, type RiskLevel } from './risk'

export type TruckStatus = 'driving' | 'break' | 'rest' | 'arrived'

export interface TruckState {
  route: string
  mile: number
  position: LonLat
  status: TruckStatus
  /** Risk level of the stretch the truck is on (at its ETA), null once arrived. */
  level: RiskLevel | null
}

/** Mile reached after `elapsedS`, interpolated between `[elapsed_s, mile]` rows. */
export function mileAtElapsed(timeline: [number, number][], elapsedS: number): number {
  const first = timeline[0]
  const last = timeline[timeline.length - 1]
  if (!first || !last) return 0
  if (elapsedS <= first[0]) return first[1]
  if (elapsedS >= last[0]) return last[1]
  let lo = 0
  let hi = timeline.length - 1
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if ((timeline[mid] as [number, number])[0] <= elapsedS) lo = mid
    else hi = mid
  }
  const [t0, m0] = timeline[lo] as [number, number]
  const [t1, m1] = timeline[hi] as [number, number]
  return t1 > t0 ? m0 + ((m1 - m0) * (elapsedS - t0)) / (t1 - t0) : m0
}

/** The checkpoint that stands for `mile` (its stretch is `[start_mile, end_mile)`). */
export function checkpointAtMile(checkpoints: Checkpoint[], mile: number): Checkpoint | null {
  let lo = 0
  let hi = checkpoints.length - 1
  if (hi < 0) return null
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if ((checkpoints[mid] as Checkpoint).end_mile <= mile) lo = mid + 1
    else hi = mid
  }
  return checkpoints[lo] ?? null
}

export function truckState(
  route: PlannedRoute,
  interval: IntervalKey,
  elapsedS: number,
): TruckState {
  const mile = mileAtElapsed(route.timeline, elapsedS)
  const position = pointAtMile(route.geometry.coordinates, route.geometry_miles, mile)
  if (elapsedS >= route.total_time_s) {
    return { route: route.id, mile, position, status: 'arrived', level: null }
  }
  const stop = route.hos_stops.find((s) => s.start_s <= elapsedS && elapsedS < s.end_s)
  const level = checkpointAtMile(route.checkpoints[interval], mile)?.level ?? null
  return { route: route.id, mile, position, status: stop ? stop.kind : 'driving', level }
}

/**
 * Risk index (0-4) at `hours` after departure, as a MapLibre expression over
 * the `h0`…`hN` properties. Between two hours it blends them linearly, so
 * the grid changes smoothly while the slider moves.
 */
export function riskAtHourExpression(hours: number, maxHour: number): unknown[] {
  const h = Math.min(Math.max(hours, 0), maxHour)
  const k = Math.floor(h)
  const f = h - k
  const at = (hour: number) => ['to-number', ['get', `h${hour}`], 0]
  if (f < 1e-6 || k >= maxHour) return at(k)
  return ['+', ['*', at(k), 1 - f], ['*', at(k + 1), f]]
}

/** Level color for a 0-4 index, with the same bands as the risk rules. */
export function riskStepColor(value: unknown[]): unknown[] {
  return [
    'step',
    value,
    RISK_META.low.color,
    ...RISK_LEVELS.slice(1).flatMap((level, i) => [i + 1, RISK_META[level].color]),
  ]
}

/** Low weather stays faint so the risky areas stand out. */
export function riskOpacity(value: unknown[]): unknown[] {
  return ['interpolate', ['linear'], value, 0, 0.04, 1, 0.3, 4, 0.5]
}

const TILE_PX = 512

/**
 * Circle radius that covers one grid cell at every zoom. A degree of
 * longitude spans `512 * 2^zoom / 360` px; a degree of latitude spans more
 * by `1 / cos(lat)` in Web Mercator, so the size uses their geometric mean.
 */
export function cellRadiusExpression(cellDeg: number, latitude: number): unknown[] {
  const stretch = 1 / Math.sqrt(Math.cos((latitude * Math.PI) / 180))
  const atZoom0 = ((cellDeg * TILE_PX) / 360) * stretch * 0.9
  return ['interpolate', ['exponential', 2], ['zoom'], 0, atZoom0, 16, atZoom0 * 2 ** 16]
}
