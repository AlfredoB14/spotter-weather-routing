/** Shapes of the JSON returned by the Django API (see backend/trips/planner.py). */
import type { RiskLevel } from '../lib/risk'

export interface PlaceMatch {
  label: string
  lat: number
  lon: number
  kind: string
}

export interface PlaceInput {
  lat: number
  lon: number
  label: string
}

export interface PlanRequest {
  origin: PlaceInput
  destination: PlaceInput
  /** ISO 8601 with offset, e.g. `2026-12-12T21:00:00.000Z`. */
  departure_at: string
  load_lb: number
  hos: boolean
}

/** Checkpoint spacing in miles, as JSON object keys. */
export type IntervalKey = '10' | '25' | '50'

export interface Checkpoint {
  mile: number
  start_mile: number
  end_mile: number
  covered_mi: number
  lat: number
  lon: number
  eta: string
  elapsed_s: number
  level: RiskLevel
  risk_index: number
  reasons: string[]
  wind_mph: number
  gust_mph: number
  rain_in_hr: number
  snow_in_hr: number
  weather_complete: boolean
}

export interface HosStop {
  kind: 'break' | 'rest'
  mile: number
  lat: number
  lon: number
  start_s: number
  end_s: number
  start_at: string
  end_at: string
}

export interface RouteMetrics {
  miles_by_level: Record<RiskLevel, number>
  avg_risk: number
  max_level: RiskLevel
  first_no_travel: { mile: number; eta: string; reasons: string[] } | null
}

export interface PlannedRoute {
  id: string
  source: 'fastest' | 'alternative' | 'eco' | 'shortest'
  length_mi: number
  drive_time_s: number
  total_time_s: number
  traffic_delay_s: number
  departure_at: string
  arrival_at: string
  geometry: { type: 'LineString'; coordinates: [number, number][] }
  /** Mile of each geometry vertex, for placing the truck and coloring segments. */
  geometry_miles: number[]
  hos_stops: HosStop[]
  /** `[elapsed_s, mile]` rows, every 5 min of driving plus both ends of each stop. */
  timeline: [number, number][]
  checkpoints: Record<IntervalKey, Checkpoint[]>
  metrics: Record<IntervalKey, RouteMetrics>
}

export interface Recommendation {
  route_id: string | null
  best_available_id: string
  ranking: string[]
  all_no_travel: boolean
  decided_by: string | null
  explanation: string[]
}

export interface HeatmapFeature {
  type: 'Feature'
  geometry: { type: 'Point'; coordinates: [number, number] }
  /** `h0` … `h48`: risk index (0–4) at departure + N hours. */
  properties: Record<string, number>
}

export interface PlanResponse {
  trip: {
    origin: PlaceInput
    destination: PlaceInput
    departure_at: string
    load_lb: number
    gross_weight_lb: number
    over_gross_limit: boolean
    hos: boolean
  }
  intervals: number[]
  default_interval: number
  routes: PlannedRoute[]
  recommendation: Record<IntervalKey, Recommendation>
  heatmap: {
    start_at: string
    hours: number
    cell_deg: number
    points: { type: 'FeatureCollection'; features: HeatmapFeature[] }
  }
  weather: {
    source: string
    /** Made-up demo weather (`WEATHER_SCENARIO` on the server), not a forecast. */
    synthetic: boolean
    locations: number
    checkpoint_cell_deg: number
  }
  notes: string[]
}
