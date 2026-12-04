interface TimeSliderProps {
  hour: number
  onChange: (hour: number) => void
}

export function TimeSlider({ hour, onChange }: TimeSliderProps) {
  return (
    <label className="time-slider">
      <span>
        Forecast hour <strong>{hour}</strong>
        <span className="slider-note"> of 48 after departure</span>
      </span>
      <input
        type="range"
        min={0}
        max={48}
        step={1}
        value={hour}
        aria-valuemin={0}
        aria-valuemax={48}
        aria-valuenow={hour}
        onChange={(event) => onChange(Number(event.target.value))}
      />
    </label>
  )
}
