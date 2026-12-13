/**
 * Plan response → GeoJSON for the map layers. Pure functions, no map code.
 *
 * Every vertex of a route geometry has its mile in `geometry_miles`, so a
 * stretch of road between two miles can be cut out without measuring
 * distances again in the browser.
 */
import type { Feature, FeatureCollection, LineString, Point } from 'geojson'

import type { IntervalKey, PlanResponse, PlannedRoute } from '../api/types'
import { RISK_LEVELS, RISK_META, type RiskLevel } from './risk'

export type LonLat = [number, number]

export interface SegmentProps {
  route: string
  level: RiskLevel
  /** Risk score 0-4, used to draw riskier stretches on top. */
  score: number
}

export interface CheckpointProps {
  route: string
  /** Index into `route.checkpoints[interval]`, for the popup. */
  index: number
  level: RiskLevel
}

export interface StopProps {
  route: string
  index: number
  kind: 'break' | 'rest'
}

/** Index of the last vertex at or before `mile` (binary search). */
function vertexBefore(miles: number[], mile: number): number {
  let lo = 0
  let hi = miles.length - 1
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2)
    if ((miles[mid] ?? Infinity) <= mile) lo = mid
    else hi = mid - 1
  }
  return lo
}

/** Position at `mile` along the line, clamped to its ends. */
export function pointAtMile(coords: LonLat[], miles: number[], mile: number): LonLat {
  const last = coords.length - 1
  if (mile <= (miles[0] ?? 0)) return coords[0] as LonLat
  if (mile >= (miles[last] ?? 0)) return coords[last] as LonLat
  const i = vertexBefore(miles, mile)
  const [a, b] = [coords[i] as LonLat, coords[i + 1] as LonLat]
  const [ma, mb] = [miles[i] as number, miles[i + 1] as number]
  const t = mb > ma ? (mile - ma) / (mb - ma) : 0
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
}

/** The part of the line between two miles, with interpolated ends. */
export function sliceLine(coords: LonLat[], miles: number[], from: number, to: number): LonLat[] {
  if (coords.length < 2 || to <= from) return []
  const inner: LonLat[] = []
  for (let i = vertexBefore(miles, from) + 1; i < coords.length; i++) {
    const mile = miles[i] as number
    if (mile >= to) break
    if (mile > from) inner.push(coords[i] as LonLat)
  }
  return [pointAtMile(coords, miles, from), ...inner, pointAtMile(coords, miles, to)]
}

/**
 * One line per run of checkpoints with the same risk level. Each checkpoint
 * colors the miles it stands for (midpoint to midpoint), so the colored
 * stretches add up to the whole route.
 */
export function routeSegments(
  route: PlannedRoute,
  interval: IntervalKey,
): Feature<LineString, SegmentProps>[] {
  const { coordinates } = route.geometry
  const miles = route.geometry_miles
  const segments: Feature<LineString, SegmentProps>[] = []
  let run: { level: RiskLevel; from: number; to: number } | null = null
  const flush = () => {
    if (!run) return
    const line = sliceLine(coordinates, miles, run.from, run.to)
    if (line.length >= 2) {
      segments.push({
        type: 'Feature',
        geometry: { type: 'LineString', coordinates: line },
        properties: { route: route.id, level: run.level, score: RISK_LEVELS.indexOf(run.level) },
      })
    }
  }
  for (const cp of route.checkpoints[interval]) {
    if (run && run.level === cp.level) run.to = cp.end_mile
    else {
      flush()
      run = { level: cp.level, from: cp.start_mile, to: cp.end_mile }
    }
  }
  flush()
  return segments
}

export function segmentsCollection(
  plan: PlanResponse,
  interval: IntervalKey,
): FeatureCollection<LineString, SegmentProps> {
  return {
    type: 'FeatureCollection',
    features: plan.routes.flatMap((route) => routeSegments(route, interval)),
  }
}

export function checkpointsCollection(
  plan: PlanResponse,
  interval: IntervalKey,
): FeatureCollection<Point, CheckpointProps> {
  return {
    type: 'FeatureCollection',
    features: plan.routes.flatMap((route) =>
      route.checkpoints[interval].map((cp, index) => ({
        type: 'Feature' as const,
        geometry: { type: 'Point' as const, coordinates: [cp.lon, cp.lat] as LonLat },
        properties: { route: route.id, index, level: cp.level },
      })),
    ),
  }
}

export function stopsCollection(plan: PlanResponse): FeatureCollection<Point, StopProps> {
  return {
    type: 'FeatureCollection',
    features: plan.routes.flatMap((route) =>
      route.hos_stops.map((stop, index) => ({
        type: 'Feature' as const,
        geometry: { type: 'Point' as const, coordinates: [stop.lon, stop.lat] as LonLat },
        properties: { route: route.id, index, kind: stop.kind },
      })),
    ),
  }
}

/** `[[west, south], [east, north]]` around every route. */
export function planBounds(plan: PlanResponse): [LonLat, LonLat] | null {
  let west = Infinity
  let south = Infinity
  let east = -Infinity
  let north = -Infinity
  for (const route of plan.routes) {
    for (const [lon, lat] of route.geometry.coordinates) {
      west = Math.min(west, lon)
      east = Math.max(east, lon)
      south = Math.min(south, lat)
      north = Math.max(north, lat)
    }
  }
  return Number.isFinite(west)
    ? [
        [west, south],
        [east, north],
      ]
    : null
}

/** MapLibre `match` expression: risk level code → color. */
export function riskColorExpression(property = 'level'): unknown[] {
  return [
    'match',
    ['get', property],
    ...RISK_LEVELS.flatMap((level) => [level, RISK_META[level].color]),
    '#9e9e9e',
  ]
}
