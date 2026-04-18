const API = import.meta.env.VITE_API || ''

export async function fetchNetwork() {
  const r = await fetch(`${API}/api/network`)
  if (!r.ok) throw new Error('network fetch failed')
  return r.json()
}

export async function fetchZones() {
  const r = await fetch(`${API}/api/construction_zones`)
  if (!r.ok) throw new Error('zones fetch failed')
  return r.json()
}

export async function runSimulation(scenarios, seed = 42) {
  const r = await fetch(`${API}/api/simulate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ scenarios, seed }),
  })
  if (!r.ok) throw new Error(await r.text())
  return r.json()
}

export async function uploadFile(file) {
  const fd = new FormData()
  fd.append('file', file)
  const r = await fetch(`${API}/api/upload`, { method: 'POST', body: fd })
  if (!r.ok) throw new Error(await r.text())
  return r.json()
}
