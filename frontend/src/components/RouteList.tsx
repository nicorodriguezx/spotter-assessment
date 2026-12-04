import type { RouteOption } from '../types'
import { RouteSummaryCard } from './RouteSummaryCard'

interface RouteListProps {
  routes: RouteOption[]
  recommendedId: string
  reason: string
  note: string
  selectedId: string
  onSelect: (id: string) => void
}

export function RouteList({
  routes,
  recommendedId,
  reason,
  note,
  selectedId,
  onSelect,
}: RouteListProps) {
  const ordered = [...routes].sort((left, right) => {
    if (left.id === recommendedId) return -1
    if (right.id === recommendedId) return 1
    return 0
  })

  return (
    <section className="route-list">
      <h2>Routes</h2>
      <p className="reason">{reason}</p>
      {ordered.map((route) => (
        <RouteSummaryCard
          key={route.id}
          route={route}
          index={routes.findIndex((item) => item.id === route.id)}
          recommended={route.id === recommendedId}
          selected={route.id === selectedId}
          onSelect={() => onSelect(route.id)}
        />
      ))}
      {note ? <p className="note">{note}</p> : null}
    </section>
  )
}
