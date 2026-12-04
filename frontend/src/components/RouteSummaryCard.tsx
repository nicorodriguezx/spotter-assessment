import { formatDuration, formatMiles, RISK_LABEL, riskLevelsWithMiles, ROUTE_COLORS } from '../format'
import { RISK_LEVELS, type RouteOption } from '../types'

interface RouteSummaryCardProps {
  route: RouteOption
  index: number
  recommended: boolean
  selected: boolean
  onSelect: () => void
}

export function RouteSummaryCard({
  route,
  index,
  recommended,
  selected,
  onSelect,
}: RouteSummaryCardProps) {
  const color = ROUTE_COLORS[index % ROUTE_COLORS.length]
  const totalMiles = RISK_LEVELS.reduce((sum, level) => sum + route.miles_by_risk[level], 0)
  const present = riskLevelsWithMiles(route.miles_by_risk)

  return (
    <article
      className={`route-card${selected ? ' selected' : ''}${recommended ? ' recommended' : ''}`}
      style={{ borderLeftColor: color }}
    >
      <button type="button" className="route-select" onClick={onSelect}>
        <header>
          <h3>Route {index + 1}</h3>
          {recommended ? <span className="badge">Recommended</span> : null}
          {route.has_no_travel ? <span className="badge danger">No travel</span> : null}
        </header>
        <p className="summary">{route.summary}</p>
        <p className="metrics">
          <span>{route.distance_mi.toFixed(0)} mi</span>
          <span>{formatDuration(route.duration_min)}</span>
          <span>Avg risk {route.avg_risk.toFixed(2)}</span>
        </p>
        {totalMiles > 0 ? (
          <div className="risk-bar" aria-hidden="true">
            {RISK_LEVELS.map((level) =>
              route.miles_by_risk[level] > 0 ? (
                <span
                  key={level}
                  className={`risk-${level}`}
                  style={{ flexGrow: route.miles_by_risk[level] }}
                />
              ) : null,
            )}
          </div>
        ) : null}
        <ul className="mile-list">
          {present.map((level) => (
            <li key={level}>
              {formatMiles(route.miles_by_risk[level])} {RISK_LABEL[level]}
            </li>
          ))}
        </ul>
      </button>
    </article>
  )
}
