import { formatEta, RISK_LABEL } from '../format'
import type { Checkpoint } from '../types'

export function CheckpointPopup({ point }: { point: Checkpoint }) {
  return (
    <div className="checkpoint-popup">
      <div className="popup-title">
        <strong>Mile {point.mile.toFixed(0)}</strong>
        <span className={`risk-pill risk-${point.risk}`}>{RISK_LABEL[point.risk]}</span>
      </div>
      <p>ETA {formatEta(point.eta)}</p>
      <dl>
        <div>
          <dt>Wind</dt>
          <dd>{point.wind_mph.toFixed(0)} mph</dd>
        </div>
        <div>
          <dt>Rain</dt>
          <dd>{point.rain_in_hr.toFixed(2)} in/hr</dd>
        </div>
        <div>
          <dt>Snow</dt>
          <dd>{point.snow_in_hr.toFixed(2)} in/hr</dd>
        </div>
      </dl>
    </div>
  )
}
