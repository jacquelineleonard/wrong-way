export default function StatsBar({ stats }) {
  const s = stats || {}
  return (
    <div className="stats">
      <div className="card">
        <div className="label">Vehicles</div>
        <div className="value">{s.vehicles ?? 0}</div>
      </div>
      <div className="card">
        <div className="label">Frames</div>
        <div className="value">{s.frames ?? 0}</div>
      </div>
      <div className="card danger">
        <div className="label">Dangerous</div>
        <div className="value">{s.alerts_dangerous ?? 0}</div>
      </div>
      <div className="card contextual">
        <div className="label">Contextual</div>
        <div className="value">{s.alerts_contextual ?? 0}</div>
      </div>
    </div>
  )
}
