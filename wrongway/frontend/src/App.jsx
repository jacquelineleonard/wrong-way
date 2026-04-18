import { useEffect, useState } from 'react'
import MapView from './components/MapView.jsx'
import StatsBar from './components/StatsBar.jsx'
import AlertFeed from './components/AlertFeed.jsx'
import PlaybackControls from './components/PlaybackControls.jsx'
import UploadWidget from './components/UploadWidget.jsx'
import usePlayback from './hooks/usePlayback.js'
import { fetchNetwork, fetchZones, runSimulation } from './utils/api.js'

export default function App() {
  const [network, setNetwork] = useState(null)
  const [zones, setZones] = useState(null)
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [scenarios, setScenarios] = useState([
    'normal', 'wrong_way', 'uturn', 'construction_diversion', 'cluster_diversion',
  ])
  const [networkError, setNetworkError] = useState(null)

  const { tick, duration, playing, play, pause, reset, vehicles, pulses } = usePlayback(result, 5)

  // Load road network & zones on first mount
  useEffect(() => {
    (async () => {
      try {
        const [n, z] = await Promise.all([fetchNetwork(), fetchZones()])
        setNetwork(n); setZones(z)
      } catch (e) {
        setNetworkError(e.message)
      }
    })()
  }, [])

  const handleRun = async () => {
    setLoading(true)
    try {
      const r = await runSimulation(scenarios, 42)
      setResult(r)
      setTimeout(play, 100)  // auto-play once data lands
    } catch (e) {
      alert('Simulation failed: ' + e.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="app-shell">
      <div className="topbar">
        <h1>🚦 Context-Aware Wrong-Way Driver Detection</h1>
        <div className="pill">
          {networkError
            ? `network error: ${networkError}`
            : network ? `${network.features.length} edges loaded` : 'loading network…'}
        </div>
      </div>

      <MapView
        network={network}
        zones={zones}
        vehicles={vehicles}
        alertPulses={pulses}
      />

      <div className="sidepanel">
        <StatsBar stats={result?.stats} />
        <AlertFeed alerts={result?.alerts} />
        <UploadWidget onResult={(r) => { setResult(r); setTimeout(play, 100) }} />
      </div>

      <PlaybackControls
        scenarios={scenarios}
        setScenarios={setScenarios}
        isPlaying={playing}
        onPlay={play}
        onPause={pause}
        onReset={reset}
        onRun={handleRun}
        tick={tick}
        duration={duration}
        loading={loading}
      />
    </div>
  )
}
