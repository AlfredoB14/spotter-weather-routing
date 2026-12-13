import { describe, expect, it } from 'vitest'

import type { Checkpoint, PlannedRoute } from '../api/types'
import type { RiskLevel } from './risk'
import {
  cellRadiusExpression,
  checkpointAtMile,
  mileAtElapsed,
  riskAtHourExpression,
  riskOpacity,
  riskStepColor,
  truckState,
} from './timeline'

// 0-100 mi in 2 h, a 30 min break at 60 mi, then 40 mi more in 50 min.
const TIMELINE: [number, number][] = [
  [0, 0],
  [3600, 50],
  [4320, 60],
  [6120, 60],
  [9120, 100],
]

function cp(start: number, end: number, level: RiskLevel): Checkpoint {
  return { start_mile: start, end_mile: end, level } as Checkpoint
}

const CHECKPOINTS = [cp(0, 25, 'low'), cp(25, 75, 'high'), cp(75, 100, 'severe')]

const ROUTE = {
  id: 'A',
  total_time_s: 9120,
  geometry: {
    type: 'LineString',
    coordinates: [
      [0, 0],
      [10, 0],
    ],
  },
  geometry_miles: [0, 100],
  timeline: TIMELINE,
  hos_stops: [{ kind: 'break', start_s: 4320, end_s: 6120 }],
  checkpoints: { '10': CHECKPOINTS, '25': CHECKPOINTS, '50': CHECKPOINTS },
} as unknown as PlannedRoute

describe('mileAtElapsed', () => {
  it.each([
    [-10, 0],
    [0, 0],
    [1800, 25],
    [3960, 55],
    [5000, 60],
    [7620, 80],
    [9120, 100],
    [99999, 100],
  ])('at %i s the truck is at mile %d', (elapsed, mile) => {
    expect(mileAtElapsed(TIMELINE, elapsed)).toBeCloseTo(mile, 6)
  })

  it('handles an empty timeline', () => {
    expect(mileAtElapsed([], 100)).toBe(0)
  })
})

describe('checkpointAtMile', () => {
  it('finds the stretch that contains the mile, ends included at the destination', () => {
    expect(checkpointAtMile(CHECKPOINTS, 0)?.level).toBe('low')
    expect(checkpointAtMile(CHECKPOINTS, 24.99)?.level).toBe('low')
    expect(checkpointAtMile(CHECKPOINTS, 25)?.level).toBe('high')
    expect(checkpointAtMile(CHECKPOINTS, 100)?.level).toBe('severe')
    expect(checkpointAtMile([], 3)).toBeNull()
  })
})

describe('truckState', () => {
  it('drives, takes the break, then arrives', () => {
    expect(truckState(ROUTE, '25', 1800)).toEqual({
      route: 'A',
      mile: 25,
      position: [2.5, 0],
      status: 'driving',
      level: 'high',
    })
    expect(truckState(ROUTE, '25', 5000)).toMatchObject({ mile: 60, status: 'break' })
    expect(truckState(ROUTE, '25', 6120)).toMatchObject({ status: 'driving' })
    expect(truckState(ROUTE, '25', 9120)).toMatchObject({
      mile: 100,
      position: [10, 0],
      status: 'arrived',
      level: null,
    })
  })
})

describe('riskAtHourExpression', () => {
  it('reads the hour directly on the hour', () => {
    expect(riskAtHourExpression(3, 48)).toEqual(['to-number', ['get', 'h3'], 0])
  })

  it('blends the two hours around a fraction', () => {
    expect(riskAtHourExpression(3.25, 48)).toEqual([
      '+',
      ['*', ['to-number', ['get', 'h3'], 0], 0.75],
      ['*', ['to-number', ['get', 'h4'], 0], 0.25],
    ])
  })

  it('clamps to the forecast range', () => {
    expect(riskAtHourExpression(-1, 48)).toEqual(['to-number', ['get', 'h0'], 0])
    expect(riskAtHourExpression(60, 48)).toEqual(['to-number', ['get', 'h48'], 0])
  })
})

describe('grid style', () => {
  const value = ['get', 'v']

  it('colors by the same bands as the risk levels', () => {
    expect(riskStepColor(value)).toEqual([
      'step',
      value,
      '#2e7d32',
      1,
      '#f9a825',
      2,
      '#ef6c00',
      3,
      '#c62828',
      4,
      '#4a148c',
    ])
  })

  it('keeps low weather faint', () => {
    expect(riskOpacity(value).slice(3, 5)).toEqual([0, 0.04])
  })

  it('sizes a cell from its degrees, larger at higher latitudes', () => {
    const [, , , , equator] = cellRadiusExpression(0.3, 0) as number[]
    const [, , , , north] = cellRadiusExpression(0.3, 60) as number[]
    expect(equator).toBeCloseTo(((0.3 * 512) / 360) * 0.9, 6)
    expect(north).toBeCloseTo((equator as number) * Math.SQRT2, 6)
    expect(cellRadiusExpression(0.3, 0).slice(0, 3)).toEqual([
      'interpolate',
      ['exponential', 2],
      ['zoom'],
    ])
  })
})
