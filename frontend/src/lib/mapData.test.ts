import { describe, expect, it } from 'vitest'

import type { Checkpoint, PlanResponse, PlannedRoute } from '../api/types'
import type { RiskLevel } from './risk'
import {
  checkpointsCollection,
  planBounds,
  pointAtMile,
  riskColorExpression,
  routeSegments,
  sliceLine,
  stopsCollection,
  type LonLat,
} from './mapData'

// A straight synthetic road along the equator: 1 degree of longitude per 10 "miles".
const COORDS: LonLat[] = [
  [0, 0],
  [1, 0],
  [2, 0],
  [4, 0],
]
const MILES = [0, 10, 20, 40]

function checkpoint(start: number, end: number, level: RiskLevel): Checkpoint {
  return {
    mile: (start + end) / 2,
    start_mile: start,
    end_mile: end,
    covered_mi: end - start,
    lat: 0,
    lon: (start + end) / 20,
    eta: '2026-12-12T21:00:00Z',
    elapsed_s: 0,
    level,
    risk_index: 0,
    reasons: [],
    wind_mph: 0,
    gust_mph: 0,
    rain_in_hr: 0,
    snow_in_hr: 0,
    weather_complete: true,
  }
}

function route(id: string, levels: RiskLevel[]): PlannedRoute {
  const step = 40 / levels.length
  const cps = levels.map((level, i) => checkpoint(i * step, (i + 1) * step, level))
  return {
    id,
    source: 'fastest',
    length_mi: 40,
    drive_time_s: 3600,
    total_time_s: 3600,
    traffic_delay_s: 0,
    departure_at: '2026-12-12T20:00:00Z',
    arrival_at: '2026-12-12T21:00:00Z',
    geometry: { type: 'LineString', coordinates: COORDS },
    geometry_miles: MILES,
    hos_stops: [
      {
        kind: 'break',
        mile: 30,
        lat: 0,
        lon: 3,
        start_s: 100,
        end_s: 1900,
        start_at: '2026-12-12T20:01:40Z',
        end_at: '2026-12-12T20:31:40Z',
      },
    ],
    timeline: [],
    checkpoints: { '10': cps, '25': cps, '50': cps },
    metrics: {} as PlannedRoute['metrics'],
  }
}

function plan(...routes: PlannedRoute[]): PlanResponse {
  return { routes } as PlanResponse
}

describe('pointAtMile', () => {
  it('interpolates inside a segment and clamps outside the line', () => {
    expect(pointAtMile(COORDS, MILES, 15)).toEqual([1.5, 0])
    expect(pointAtMile(COORDS, MILES, 30)).toEqual([3, 0])
    expect(pointAtMile(COORDS, MILES, -5)).toEqual([0, 0])
    expect(pointAtMile(COORDS, MILES, 99)).toEqual([4, 0])
  })

  it('lands exactly on vertices', () => {
    expect(pointAtMile(COORDS, MILES, 20)).toEqual([2, 0])
  })
})

describe('sliceLine', () => {
  it('keeps the vertices inside and interpolates both ends', () => {
    expect(sliceLine(COORDS, MILES, 5, 30)).toEqual([
      [0.5, 0],
      [1, 0],
      [2, 0],
      [3, 0],
    ])
  })

  it('does not repeat a vertex that is also an end', () => {
    expect(sliceLine(COORDS, MILES, 10, 20)).toEqual([
      [1, 0],
      [2, 0],
    ])
  })

  it('covers the whole line', () => {
    expect(sliceLine(COORDS, MILES, 0, 40)).toEqual(COORDS)
  })

  it('is empty for an empty range', () => {
    expect(sliceLine(COORDS, MILES, 12, 12)).toEqual([])
  })
})

describe('routeSegments', () => {
  it('merges neighbouring checkpoints with the same level', () => {
    const segments = routeSegments(route('A', ['low', 'low', 'high', 'low']), '25')
    expect(segments.map((s) => [s.properties.level, s.geometry.coordinates])).toEqual([
      [
        'low',
        [
          [0, 0],
          [1, 0],
          [2, 0],
        ],
      ],
      [
        'high',
        [
          [2, 0],
          [3, 0],
        ],
      ],
      [
        'low',
        [
          [3, 0],
          [4, 0],
        ],
      ],
    ])
    expect(segments.map((s) => s.properties.score)).toEqual([0, 2, 0])
  })

  it('draws a single line when the whole route has one level', () => {
    const segments = routeSegments(route('B', ['moderate', 'moderate']), '10')
    expect(segments).toHaveLength(1)
    expect(segments[0]?.properties).toEqual({ route: 'B', level: 'moderate', score: 1 })
    expect(segments[0]?.geometry.coordinates).toEqual(COORDS)
  })
})

describe('collections', () => {
  const both = plan(route('A', ['low', 'severe']), route('B', ['no_travel']))

  it('lists checkpoints with their route and index', () => {
    const features = checkpointsCollection(both, '25').features
    expect(features.map((f) => f.properties)).toEqual([
      { route: 'A', index: 0, level: 'low' },
      { route: 'A', index: 1, level: 'severe' },
      { route: 'B', index: 0, level: 'no_travel' },
    ])
    expect(features[1]?.geometry.coordinates).toEqual([3, 0])
  })

  it('lists HOS stops', () => {
    expect(stopsCollection(both).features.map((f) => f.properties)).toEqual([
      { route: 'A', index: 0, kind: 'break' },
      { route: 'B', index: 0, kind: 'break' },
    ])
  })

  it('bounds every route', () => {
    const other = route('C', ['low'])
    other.geometry = {
      type: 'LineString',
      coordinates: [
        [-1, -2],
        [5, 3],
      ],
    }
    expect(planBounds(plan(route('A', ['low']), other))).toEqual([
      [-1, -2],
      [5, 3],
    ])
    expect(planBounds(plan())).toBeNull()
  })
})

describe('riskColorExpression', () => {
  it('maps every level to its color with a grey fallback', () => {
    const expression = riskColorExpression()
    expect(expression.slice(0, 2)).toEqual(['match', ['get', 'level']])
    expect(expression).toHaveLength(2 + 5 * 2 + 1)
    expect(expression.at(-1)).toBe('#9e9e9e')
  })
})
