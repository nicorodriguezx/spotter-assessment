export const RISK_LEVELS = ['low', 'moderate', 'high', 'severe', 'no_travel'] as const

export type RiskLevel = (typeof RISK_LEVELS)[number]

export type MilesByRisk = Record<RiskLevel, number>

export interface Place {
  label: string
  lat: number
  lon: number
}

export interface Checkpoint {
  lat: number
  lon: number
  mile: number
  eta: string
  wind_mph: number
  rain_in_hr: number
  snow_in_hr: number
  risk: RiskLevel
}

export interface RouteGeometry {
  type: 'LineString'
  coordinates: [number, number][]
}

export interface RouteOption {
  id: string
  provider: string
  summary: string
  distance_mi: number
  duration_min: number
  geometry: RouteGeometry
  checkpoints: Checkpoint[]
  miles_by_risk: MilesByRisk
  avg_risk: number
  has_no_travel: boolean
}

export interface HeatPoint {
  lat: number
  lon: number
  scores: number[]
}

export interface Heatmap {
  id: string
  points: HeatPoint[]
}

export interface PlanResponse {
  routes: RouteOption[]
  recommended_route_id: string
  reason: string
  routes_note: string
  interval_miles: number
  load_lb: number
  departure: string
  heatmap: Heatmap
}

export interface PlanRequest {
  origin: string
  destination: string
  departure: string
  load_lb: number
  interval_miles: number
}
