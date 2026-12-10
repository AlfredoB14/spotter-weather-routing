/**
 * Risk levels shared with the API (`level` field on checkpoints).
 * Order matters: the index is the numeric score used for averages and the heatmap.
 */
export const RISK_LEVELS = ['low', 'moderate', 'high', 'severe', 'no_travel'] as const

export type RiskLevel = (typeof RISK_LEVELS)[number]

export const RISK_META: Record<RiskLevel, { label: string; color: string }> = {
  low: { label: 'Low', color: '#2e7d32' },
  moderate: { label: 'Moderate', color: '#f9a825' },
  high: { label: 'High', color: '#ef6c00' },
  severe: { label: 'Severe', color: '#c62828' },
  no_travel: { label: 'No Travel', color: '#4a148c' },
}

export function riskScore(level: RiskLevel): number {
  return RISK_LEVELS.indexOf(level)
}

/** Maps a continuous 0–4 score back to the level whose band contains it. */
export function riskFromScore(score: number): RiskLevel {
  const index = Math.min(RISK_LEVELS.length - 1, Math.max(0, Math.floor(score)))
  return RISK_LEVELS[index] as RiskLevel
}
