import { RISK_LABEL } from '../format'
import { RISK_LEVELS } from '../types'

export function RiskLegend() {
  return (
    <ul className="legend">
      {RISK_LEVELS.map((level) => (
        <li key={level}>
          <span className={`swatch risk-${level}`} />
          {RISK_LABEL[level]}
        </li>
      ))}
    </ul>
  )
}
