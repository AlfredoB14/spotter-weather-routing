import { describe, expect, it } from 'vitest'

import { RISK_LEVELS, RISK_META, riskFromScore, riskScore } from './risk'

describe('risk levels', () => {
  it('scores levels from 0 (low) to 4 (no travel)', () => {
    expect(RISK_LEVELS.map(riskScore)).toEqual([0, 1, 2, 3, 4])
  })

  it('gives every level a distinct color', () => {
    const colors = RISK_LEVELS.map((level) => RISK_META[level].color)
    expect(new Set(colors).size).toBe(RISK_LEVELS.length)
  })

  it.each([
    [0, 'low'],
    [0.99, 'low'],
    [1, 'moderate'],
    [2.5, 'high'],
    [3.999, 'severe'],
    [4, 'no_travel'],
    [-1, 'low'],
    [9, 'no_travel'],
  ] as const)('maps score %s to %s', (score, level) => {
    expect(riskFromScore(score)).toBe(level)
  })
})
