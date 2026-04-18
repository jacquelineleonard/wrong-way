export default function AlertFeed({ alerts }) {
  if (!alerts || alerts.length === 0) {
    return (
      <>
        <div className="alerts-header">Alerts</div>
        <div className="alerts-list" style={{ color: '#8993c2', fontSize: 13 }}>
          No alerts yet. Click <b>Run Simulation</b> to begin.
        </div>
      </>
    )
  }

  // newest first
  const sorted = [...alerts].sort((a, b) => b.start_ts - a.start_ts)
  return (
    <>
      <div className="alerts-header">Alerts ({alerts.length})</div>
      <div className="alerts-list">
        {sorted.map(a => (
          <div key={a.alert_id} className={`alert-row ${a.severity}`}>
            <div className="top">
              <span className="veh">{a.vehicle_id}</span>
              <span>{a.severity === 'dangerous_wrong_way' ? '⚠ DANGER' : 'ⓘ CONTEXTUAL'}</span>
            </div>
            <div className="reason">{a.reason}</div>
            <div className="top" style={{ marginTop: 4 }}>
              <span>{a.frame_count} frames</span>
              <span>{new Date(a.start_ts * 1000).toLocaleTimeString()}</span>
            </div>
          </div>
        ))}
      </div>
    </>
  )
}
