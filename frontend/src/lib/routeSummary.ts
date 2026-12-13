/** Text and proportions for the route cards. Pure functions, tested on their own. */
import type { HosStop, IntervalKey, PlanResponse, PlannedRoute } from '../api/types'
import { formatDuration, formatMiles } from './format'
import { RISK_LEVELS, RISK_META, type RiskLevel } from './risk'

export const SOURCE_LABELS: Record<PlannedRoute['source'], string> = {
  fastest: 'Fastest',
  alternative: 'Alternative',
  eco: 'Eco',
  shortest: 'Shortest',
}

/** The ranking criteria, in the order the API applies them. */
export const CRITERIA = [
  { code: 'no_travel_miles', label: 'No Travel' },
  { code: 'severe_miles', label: 'Severe' },
  { code: 'high_miles', label: 'High' },
  { code: 'avg_risk', label: 'Avg. risk' },
  { code: 'total_time', label: 'Total time' },
] as const

export interface BarPart {
  level: RiskLevel
  miles: number
  /** Share of the route, 0-100; the parts add up to 100. */
  percent: number
}

/** Stacked bar of miles per level, Low first, skipping empty levels. */
export function levelBar(milesByLevel: Record<RiskLevel, number>): BarPart[] {
  const total = RISK_LEVELS.reduce((sum, level) => sum + (milesByLevel[level] ?? 0), 0)
  if (total <= 0) return []
  return RISK_LEVELS.filter((level) => (milesByLevel[level] ?? 0) > 0).map((level) => ({
    level,
    miles: milesByLevel[level],
    percent: (milesByLevel[level] / total) * 100,
  }))
}

/** `25 mi Severe · 40 mi High`, worst first; Low miles are left out. */
export function riskBreakdown(milesByLevel: Record<RiskLevel, number>): string {
  const parts = [...RISK_LEVELS]
    .reverse()
    .filter((level) => level !== 'low' && (milesByLevel[level] ?? 0) >= 0.05)
    .map((level) => `${formatMiles(milesByLevel[level])} ${RISK_META[level].label}`)
  return parts.length > 0 ? parts.join(' · ') : 'Low risk all the way'
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

export function stopSummary(stops: HosStop[]): string {
  const breaks = stops.filter((s) => s.kind === 'break').length
  const rests = stops.filter((s) => s.kind === 'rest').length
  const parts = [breaks && plural(breaks, 'break'), rests && plural(rests, 'rest')].filter(Boolean)
  return parts.length > 0 ? parts.join(', ') : 'no HOS stops'
}

/** Routes in ranking order for the interval, best first. */
export function rankedRoutes(plan: PlanResponse, interval: IntervalKey): PlannedRoute[] {
  const order = plan.recommendation[interval].ranking
  return [...plan.routes].sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id))
}

/** `+1 h 05 min`, `−20 min` or `same time`, rounded to the minute. */
export function timeDelta(seconds: number): string {
  const minutes = Math.round(seconds / 60)
  if (minutes === 0) return 'same time'
  return `${minutes > 0 ? '+' : '−'}${formatDuration(Math.abs(minutes) * 60)}`
}

export type CriterionCode = (typeof CRITERIA)[number]['code']

/** The number the API ranks a route on for one criterion (lower is better). */
export function criterionValue(
  route: PlannedRoute,
  interval: IntervalKey,
  code: CriterionCode,
): number {
  const metrics = route.metrics[interval]
  switch (code) {
    case 'no_travel_miles':
      return metrics.miles_by_level.no_travel
    case 'severe_miles':
      return metrics.miles_by_level.severe
    case 'high_miles':
      return metrics.miles_by_level.high
    case 'avg_risk':
      return metrics.avg_risk
    case 'total_time':
      return route.total_time_s
  }
}

/** Same precision as the API's explanation: miles to 0.1, average risk to 0.01. */
export function formatCriterion(code: CriterionCode, value: number): string {
  if (code === 'avg_risk') return value.toFixed(2)
  if (code === 'total_time') return formatDuration(value)
  return `${value.toLocaleString('en-US', { maximumFractionDigits: 1 })} mi`
}
