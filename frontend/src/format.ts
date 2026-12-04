import { RISK_LEVELS, type RiskLevel } from './types'

export const RISK_LABEL: Record<RiskLevel, string> = {
  low: 'Low',
  moderate: 'Moderate',
  high: 'High',
  severe: 'Severe',
  no_travel: 'No travel',
}

export const ROUTE_COLORS = ['#1d4e89', '#0f7b6c', '#a15c07']

export function formatDuration(minutes: number): string {
  const total = Math.round(minutes)
  const hours = Math.floor(total / 60)
  const mins = total % 60
  if (hours === 0) {
    return `${mins} min`
  }
  return `${hours} h ${mins} min`
}

export function formatEta(iso: string): string {
  const date = new Date(iso)
  return date.toLocaleString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

export function formatMiles(miles: number): string {
  return `${miles.toFixed(miles >= 10 ? 0 : 1)} mi`
}

export function riskLevelsWithMiles(miles: Record<RiskLevel, number>): RiskLevel[] {
  return RISK_LEVELS.filter((level) => miles[level] > 0.05)
}
