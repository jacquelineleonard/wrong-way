import { useRef, useState } from 'react'
import { uploadFile } from '../utils/api.js'

export default function UploadWidget({ onResult }) {
  const ref = useRef(null)
  const [status, setStatus] = useState('')

  const handleChange = async (e) => {
    const f = e.target.files?.[0]
    if (!f) return
    setStatus('Uploading…')
    try {
      const r = await uploadFile(f)
      setStatus(`Parsed ${r.stats.vehicles} vehicles, ${r.stats.alerts_total} alerts.`)
      onResult(r)
    } catch (err) {
      setStatus('Failed: ' + err.message)
    }
    if (ref.current) ref.current.value = ''
  }

  return (
    <div className="upload-widget">
      <div style={{ marginBottom: 6 }}>Upload trace (.csv or .gpx)</div>
      <input ref={ref} type="file" accept=".csv,.gpx" onChange={handleChange} />
      {status && <div style={{ marginTop: 6 }}>{status}</div>}
    </div>
  )
}
