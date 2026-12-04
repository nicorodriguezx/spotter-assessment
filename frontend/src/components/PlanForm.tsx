import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { defaultDepartureLocal, searchPlaces, withLocalOffset } from '../api'
import type { Place, PlanRequest } from '../types'

interface PlanFormProps {
  loading: boolean
  onSubmit: (input: PlanRequest) => void
}

export function PlanForm({ loading, onSubmit }: PlanFormProps) {
  const [origin, setOrigin] = useState('')
  const [destination, setDestination] = useState('')
  const [departure, setDeparture] = useState(defaultDepartureLocal)
  const [loadLb, setLoadLb] = useState('30000')
  const [intervalMiles, setIntervalMiles] = useState(25)
  const [formError, setFormError] = useState('')

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    const weight = Number(loadLb)
    if (!origin.trim() || !destination.trim()) {
      setFormError('Enter an origin and a destination.')
      return
    }
    if (!Number.isFinite(weight) || weight < 0) {
      setFormError('Load weight must be zero or a positive number of pounds.')
      return
    }
    try {
      setFormError('')
      onSubmit({
        origin: origin.trim(),
        destination: destination.trim(),
        departure: withLocalOffset(departure),
        load_lb: weight,
        interval_miles: intervalMiles,
      })
    } catch (error) {
      setFormError(error instanceof Error ? error.message : 'Check the departure time.')
    }
  }

  return (
    <form className="plan-form" onSubmit={handleSubmit}>
      <PlaceField label="Origin" value={origin} onChange={setOrigin} />
      <PlaceField label="Destination" value={destination} onChange={setDestination} />
      <label>
        Departure
        <input
          type="datetime-local"
          value={departure}
          onChange={(event) => setDeparture(event.target.value)}
          required
        />
      </label>
      <div className="form-row">
        <label>
          Load (lb)
          <input
            type="number"
            min={0}
            step={100}
            value={loadLb}
            onChange={(event) => setLoadLb(event.target.value)}
            required
          />
        </label>
        <label>
          Weather every
          <select
            value={intervalMiles}
            onChange={(event) => setIntervalMiles(Number(event.target.value))}
          >
            <option value={10}>10 miles</option>
            <option value={25}>25 miles</option>
            <option value={50}>50 miles</option>
          </select>
        </label>
      </div>
      <p className="hint">
        30,000 lb and 40,000 lb are not over the wind limits. The time at each checkpoint is the
        estimated arrival, not the departure.
      </p>
      {formError ? <p className="form-error">{formError}</p> : null}
      <button type="submit" disabled={loading}>
        {loading ? 'Planning routes…' : 'Compare routes'}
      </button>
    </form>
  )
}

function PlaceField({
  label,
  value,
  onChange,
}: {
  label: string
  value: string
  onChange: (value: string) => void
}) {
  const listId = useId()
  const [options, setOptions] = useState<Place[]>([])
  const [optionsQuery, setOptionsQuery] = useState('')
  const [dismissed, setDismissed] = useState(false)
  const skipSearch = useRef(false)
  const query = value.trim()
  const open = !dismissed && query.length >= 2 && optionsQuery === query && options.length > 0

  useEffect(() => {
    if (skipSearch.current) {
      skipSearch.current = false
      return
    }
    if (query.length < 2) {
      return
    }
    const timer = window.setTimeout(() => {
      searchPlaces(query)
        .then((places) => {
          setOptions(places)
          setOptionsQuery(query)
          setDismissed(false)
        })
        .catch(() => {
          setOptions([])
          setOptionsQuery(query)
        })
    }, 300)
    return () => window.clearTimeout(timer)
  }, [query])

  return (
    <label className="place-field">
      {label}
      <input
        value={value}
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        placeholder="City, State"
        autoComplete="off"
        onChange={(event) => {
          setDismissed(false)
          onChange(event.target.value)
        }}
        onFocus={() => setDismissed(false)}
        onBlur={() => {
          window.setTimeout(() => setDismissed(true), 150)
        }}
      />
      {open ? (
        <ul id={listId} className="suggestions" role="listbox">
          {options.map((place) => (
            <li key={`${place.label}-${place.lat}`}>
              <button
                type="button"
                role="option"
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => {
                  skipSearch.current = true
                  onChange(place.label)
                  setDismissed(true)
                }}
              >
                {place.label}
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </label>
  )
}
