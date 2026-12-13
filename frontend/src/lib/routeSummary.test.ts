import { describe, expect, it } from 'vitest'

import type { HosStop, PlanResponse, PlannedRoute } from '../api/types'
import type { RiskLevel } from './risk'
import {
  CRITERIA,
  criterionValue,
  formatCriterion,
  levelBar,
  rankedRoutes,
  riskBreakdown,
  stopSummary,
  timeDelta,
} from './routeSummary'

const miles = (values: Partial<Record<RiskLevel, number>>): Record<RiskLevel, number> => ({
  low: 0,
  moderate: 0,
  high: 0,
  severe: 0,
  no_travel: 0,
  ...values,
})

describe('levelBar', () => {
  it('splits the route by level, Low first, without empty levels', () => {
    const bar = levelBar(miles({ low: 150, severe: 25, high: 25 }))
    expect(bar.map((p) => [p.level, p.miles, p.percent])).toEqual([
      ['low', 150, 75],
      ['high', 25, 12.5],
      ['severe', 25, 12.5],
    ])
  })

  it('is empty for a route with no miles', () => {
    expect(levelBar(miles({}))).toEqual([])
  })
})

describe('riskBreakdown', () => {
  it('lists the risky miles, worst first', () => {
    expect(riskBreakdown(miles({ low: 500, moderate: 120, high: 40.2, no_travel: 12.5 }))).toBe(
      '13 mi No Travel · 40 mi High · 120 mi Moderate',
    )
  })

  it('says so when the whole route is Low', () => {
    expect(riskBreakdown(miles({ low: 535 }))).toBe('Low risk all the way')
    expect(riskBreakdown(miles({ low: 535, high: 0.01 }))).toBe('Low risk all the way')
  })
})

describe('stopSummary', () => {
  const stop = (kind: 'break' | 'rest') => ({ kind }) as HosStop

  it.each([
    [[], 'no HOS stops'],
    [[stop('break')], '1 break'],
    [[stop('break'), stop('rest'), stop('break')], '2 breaks, 1 rest'],
  ])('%#', (stops, text) => {
    expect(stopSummary(stops)).toBe(text)
  })
})

describe('rankedRoutes', () => {
  it('orders the routes as the recommendation ranks them', () => {
    const route = (id: string) => ({ id }) as PlannedRoute
    const plan = {
      routes: [route('A'), route('B'), route('C')],
      recommendation: { '25': { ranking: ['B', 'C', 'A'] } },
    } as unknown as PlanResponse
    expect(rankedRoutes(plan, '25').map((r) => r.id)).toEqual(['B', 'C', 'A'])
  })
})

describe('timeDelta', () => {
  it.each([
    [0, 'same time'],
    [20, 'same time'],
    [3900, '+1 h 5 min'],
    [-1200, '−20 min'],
  ])('%i s → %s', (seconds, text) => {
    expect(timeDelta(seconds)).toBe(text)
  })
})

describe('CRITERIA', () => {
  it('follows the API ranking order', () => {
    expect(CRITERIA.map((c) => c.code)).toEqual([
      'no_travel_miles',
      'severe_miles',
      'high_miles',
      'avg_risk',
      'total_time',
    ])
  })
})

describe('criterionValue and formatCriterion', () => {
  const route = {
    total_time_s: 30_600,
    metrics: {
      '25': { miles_by_level: miles({ severe: 12.34, high: 1234.5 }), avg_risk: 0.456 },
    },
  } as unknown as PlannedRoute

  it.each([
    ['no_travel_miles', 0, '0 mi'],
    ['severe_miles', 12.34, '12.3 mi'],
    ['high_miles', 1234.5, '1,234.5 mi'],
    ['avg_risk', 0.456, '0.46'],
    ['total_time', 30_600, '8 h 30 min'],
  ] as const)('%s', (code, value, text) => {
    expect(criterionValue(route, '25', code)).toBe(value)
    expect(formatCriterion(code, value)).toBe(text)
  })
})
