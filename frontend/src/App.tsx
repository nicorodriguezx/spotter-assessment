import { useState } from 'react'
import { planTrip } from './api'
import { MapView } from './components/MapView'
import { PlanForm } from './components/PlanForm'
import { RiskLegend } from './components/RiskLegend'
import { RouteList } from './components/RouteList'
import { TimeSlider } from './components/TimeSlider'
import type { PlanRequest, PlanResponse } from './types'

export default function App() {
  const [plan, setPlan] = useState<PlanResponse | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [hour, setHour] = useState(0)

  async function handleSubmit(input: PlanRequest) {
    setLoading(true)
    setError('')
    try {
      const result = await planTrip(input)
      setPlan(result)
      setSelectedId(result.recommended_route_id)
      setHour(0)
    } catch (caught) {
      setPlan(null)
      setSelectedId(null)
      setError(caught instanceof Error ? caught.message : 'The trip could not be planned.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <p className="eyebrow">US truck routing</p>
          <h1>Weather-aware route check</h1>
        </div>
      </header>
      <div className="workspace">
        <aside className="sidebar">
          <PlanForm loading={loading} onSubmit={handleSubmit} />
          {error ? (
            <p className="banner" role="alert">
              {error}
            </p>
          ) : null}
          {loading ? <p className="status">Checking roads and the forecast…</p> : null}
          {plan ? (
            <RouteList
              routes={plan.routes}
              recommendedId={plan.recommended_route_id}
              reason={plan.reason}
              note={plan.routes_note}
              selectedId={selectedId ?? plan.recommended_route_id}
              onSelect={setSelectedId}
            />
          ) : (
            <p className="empty">
              Enter two US cities. The app returns up to three routes and marks the one with the
              safest weather for the load.
            </p>
          )}
          <RiskLegend />
          {plan ? <TimeSlider hour={hour} onChange={setHour} /> : null}
        </aside>
        <main className="map-pane">
          {plan ? null : (
            <p className="map-empty">Plan a trip to draw routes, checkpoints, and the forecast.</p>
          )}
          <MapView
            routes={plan?.routes ?? []}
            selectedId={selectedId}
            heatmap={plan?.heatmap.points ?? []}
            hour={hour}
          />
        </main>
      </div>
    </div>
  )
}
