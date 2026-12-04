import { memo, useEffect } from 'react'
import { CircleMarker, MapContainer, Polyline, Popup, TileLayer, useMap } from 'react-leaflet'
import { ROUTE_COLORS } from '../format'
import type { HeatPoint, RouteOption } from '../types'
import { CheckpointPopup } from './CheckpointPopup'
import { HeatmapLayer } from './HeatmapLayer'

interface MapViewProps {
  routes: RouteOption[]
  selectedId: string | null
  heatmap: HeatPoint[]
  hour: number
}

const RISK_COLOR: Record<string, string> = {
  low: '#2f7d4a',
  moderate: '#c8960a',
  high: '#e06a12',
  severe: '#c62828',
  no_travel: '#6a1b9a',
}

export function MapView({ routes, selectedId, heatmap, hour }: MapViewProps) {
  return (
    <MapContainer
      center={[39.8, -98.6]}
      zoom={4}
      className="map"
      scrollWheelZoom
    >
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <RouteGraphics routes={routes} selectedId={selectedId} />
      <HeatmapLayer points={heatmap} hour={hour} />
    </MapContainer>
  )
}

const RouteGraphics = memo(function RouteGraphics({
  routes,
  selectedId,
}: {
  routes: RouteOption[]
  selectedId: string | null
}) {
  const ordered = [...routes].sort((left, right) =>
    left.id === selectedId ? 1 : right.id === selectedId ? -1 : 0,
  )
  return (
    <>
      {routes.length > 0 ? <FitToRoutes routes={routes} selectedId={selectedId} /> : null}
      {ordered.map((route) => {
        const index = routes.findIndex((item) => item.id === route.id)
        const selected = route.id === selectedId
        const positions = route.geometry.coordinates.map(
          ([lon, lat]) => [lat, lon] as [number, number],
        )
        return (
          <Polyline
            key={route.id}
            positions={positions}
            pathOptions={{
              color: ROUTE_COLORS[index % ROUTE_COLORS.length],
              weight: selected ? 7 : 4,
              opacity: selected ? 0.95 : 0.45,
            }}
          />
        )
      })}
      {routes.flatMap((route) =>
        route.checkpoints.map((point) => (
          <CircleMarker
            key={`${route.id}-${point.mile}`}
            center={[point.lat, point.lon]}
            radius={route.id === selectedId ? 8 : 5}
            pathOptions={{
              color: '#ffffff',
              weight: 2,
              fillColor: RISK_COLOR[point.risk],
              fillOpacity: route.id === selectedId ? 1 : 0.75,
            }}
          >
            <Popup>
              <CheckpointPopup point={point} />
            </Popup>
          </CircleMarker>
        )),
      )}
    </>
  )
})

function FitToRoutes({ routes, selectedId }: { routes: RouteOption[]; selectedId: string | null }) {
  const map = useMap()
  useEffect(() => {
    const chosen = routes.find((route) => route.id === selectedId) ?? null
    const source = chosen ? [chosen] : routes
    const latLngs = source.flatMap((route) =>
      route.geometry.coordinates.map(([lon, lat]) => [lat, lon] as [number, number]),
    )
    if (latLngs.length > 0) {
      map.fitBounds(latLngs, { padding: [32, 32] })
    }
  }, [map, routes, selectedId])
  return null
}
