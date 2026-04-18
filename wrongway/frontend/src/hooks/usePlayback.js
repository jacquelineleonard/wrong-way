import { useEffect, useMemo, useRef, useState } from 'react'

/**
 * Local playback driver. Takes the /api/simulate result and:
 *   - buckets frames by integer-second offset from t0
 *   - on each tick, updates a `vehicles` map (vid -> latest pos/heading)
 *   - surfaces pulses for alerts whose start_ts matches the current second
 *
 * Why local rather than the WebSocket? The WS also works (and is wired
 * server-side), but driving playback locally from the single /api/simulate
 * response means the UI survives reloads and we avoid stutter from network.
 * The WS is there for teams that want live feeds.
 */
export default function usePlayback(result, speed = 5) {
  const [tick, setTick] = useState(0)
  const [playing, setPlaying] = useState(false)

  // Pre-compute frame buckets and alert buckets keyed by integer second offset
  const { bucketsByT, alertsByT, duration, vehicleState } = useMemo(() => {
    if (!result || !result.frames || result.frames.length === 0) {
      return { bucketsByT: {}, alertsByT: {}, duration: 0, vehicleState: {} }
    }
    const frames = result.frames
    const t0 = Math.min(...frames.map(f => f.timestamp))
    const bucketsByT = {}
    const alertsByT = {}
    const vehicleState = {}  // vid -> { dangerousEpisodes: [[s,e]], contextualEpisodes: [[s,e]] }

    for (const f of frames) {
      const k = Math.floor(f.timestamp - t0)
      ;(bucketsByT[k] ||= []).push(f)
    }
    for (const a of result.alerts) {
      const k = Math.floor(a.start_ts - t0)
      ;(alertsByT[k] ||= []).push(a)
      const state = a.severity === 'dangerous_wrong_way' ? 'dangerous' : 'contextual'
      ;(vehicleState[a.vehicle_id] ||= []).push({
        state,
        start: Math.floor(a.start_ts - t0),
        end:   Math.ceil(a.end_ts - t0),
      })
    }
    const keys = Object.keys(bucketsByT).map(Number)
    const duration = keys.length ? Math.max(...keys) : 0
    return { bucketsByT, alertsByT, duration, vehicleState }
  }, [result])

  // Running vehicle positions + pulses
  const [vehicles, setVehicles] = useState({})
  const [pulses, setPulses] = useState([])

  // Reset when a new result arrives
  useEffect(() => {
    setTick(0); setPlaying(false); setVehicles({}); setPulses([])
  }, [result])

  // Animation loop
  const rafRef = useRef(null)
  const lastStepRef = useRef(0)
  useEffect(() => {
    if (!playing) return
    const stepMs = 1000 / speed
    function loop(ts) {
      if (ts - lastStepRef.current >= stepMs) {
        lastStepRef.current = ts
        setTick(prev => {
          const next = prev + 1
          if (next > duration) { setPlaying(false); return prev }
          return next
        })
      }
      rafRef.current = requestAnimationFrame(loop)
    }
    rafRef.current = requestAnimationFrame(loop)
    return () => { if (rafRef.current) cancelAnimationFrame(rafRef.current) }
  }, [playing, duration, speed])

  // Update vehicles + pulses whenever tick changes
  useEffect(() => {
    const bucket = bucketsByT[tick] || []
    if (bucket.length) {
      setVehicles(prev => {
        const next = { ...prev }
        for (const f of bucket) {
          // Determine state from alert episodes
          let state = 'normal'
          const eps = vehicleState[f.vehicle_id] || []
          for (const ep of eps) {
            if (tick >= ep.start && tick <= ep.end) { state = ep.state; break }
          }
          next[f.vehicle_id] = {
            lat: f.lat, lon: f.lon, heading: f.heading, speed: f.speed, state,
          }
        }
        return next
      })
    }
    const newAlerts = alertsByT[tick] || []
    setPulses(prev => {
      const kept = prev.filter(p => tick - p.ts < 5)  // fade pulses older than 5 ticks
      if (!newAlerts.length) return kept.length === prev.length ? prev : kept
      return [
        ...kept,
        ...newAlerts.map(a => ({ lat: a.lat, lon: a.lon, severity: a.severity, ts: tick })),
      ]
    })
  }, [tick, bucketsByT, alertsByT, vehicleState])

  return {
    tick, duration, playing,
    play:  () => setPlaying(true),
    pause: () => setPlaying(false),
    reset: () => { setTick(0); setPlaying(false); setVehicles({}); setPulses([]) },
    vehicles, pulses,
  }
}
