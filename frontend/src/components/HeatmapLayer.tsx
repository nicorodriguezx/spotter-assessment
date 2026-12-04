import { useEffect, useState } from 'react'
import { useMap } from 'react-leaflet'
import L from 'leaflet'
import { HeatLayer } from 'leaflet.heat'
import type { HeatPoint } from '../types'

interface HeatmapLayerProps {
  points: HeatPoint[]
  hour: number
}

const HEAT_OPTIONS = {
  radius: 28,
  blur: 22,
  max: 1,
  minOpacity: 0.28,
  gradient: {
    0: '#2f7d4a',
    0.25: '#c8960a',
    0.5: '#e06a12',
    0.75: '#c62828',
    1: '#6a1b9a',
  },
}

export function HeatmapLayer({ points, hour }: HeatmapLayerProps) {
  const map = useMap()
  const paintedHour = useDebounced(hour, 40)

  useEffect(() => {
    const layer = new HeatLayer(
      points.map((point) => [point.lat, point.lon, (point.scores[paintedHour] ?? 0) / 4]),
      HEAT_OPTIONS,
    ) as unknown as L.Layer
    layer.addTo(map)
    return () => {
      map.removeLayer(layer)
    }
  }, [map, points, paintedHour])

  return null
}

function useDebounced(value: number, delayMs: number): number {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delayMs)
    return () => window.clearTimeout(timer)
  }, [value, delayMs])
  return debounced
}
