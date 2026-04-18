const ALL_SCENARIOS = [
  { id: 'normal',                 label: 'Normal' },
  { id: 'wrong_way',              label: 'Wrong-way' },
  { id: 'uturn',                  label: 'U-turn' },
  { id: 'construction_diversion', label: 'Construction' },
  { id: 'cluster_diversion',      label: 'Cluster' },
]

export default function PlaybackControls({
  scenarios, setScenarios,
  isPlaying, onPlay, onPause, onReset, onRun,
  tick, duration, loading,
}) {
  const toggle = (id) => {
    setScenarios(prev => prev.includes(id) ? prev.filter(s => s !== id) : [...prev, id])
  }
  return (
    <div className="playback">
      <button className="primary" onClick={onRun} disabled={loading}>
        {loading ? 'Running…' : 'Run Simulation'}
      </button>
      <button onClick={isPlaying ? onPause : onPlay} disabled={duration === 0}>
        {isPlaying ? 'Pause' : 'Play'}
      </button>
      <button onClick={onReset} disabled={duration === 0}>Reset</button>

      <div className="scenario-chips">
        {ALL_SCENARIOS.map(s => (
          <label key={s.id}>
            <input
              type="checkbox"
              checked={scenarios.includes(s.id)}
              onChange={() => toggle(s.id)}
            />
            {s.label}
          </label>
        ))}
      </div>

      <div className="spacer" />
      <span className="tick">t = {tick}s / {duration}s</span>
      <progress value={tick} max={Math.max(duration, 1)} />
    </div>
  )
}
