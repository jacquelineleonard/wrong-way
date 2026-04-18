import { useEffect, useRef } from 'react'
import maplibregl from 'maplibre-gl'

/**
 * MapLibre GL map that renders:
 *   - OSM road network with directional arrows for one-way roads
 *   - Construction / diversion polygons
 *   - Live moving vehicle markers with heading
 *   - Alert pulses (red for dangerous, orange for contextual)
 *
 * Uses a public demo style; no API key required.
 */
export default function MapView({
  network,           // GeoJSON FeatureCollection
  zones,             // GeoJSON FeatureCollection
  vehicles,          // { [vid]: { lat, lon, heading, speed } }
  alertPulses,       // [{ lat, lon, severity, ts }]
}) {
  const mapRef = useRef(null)
  const containerRef = useRef(null)

  // ---- init ----
  useEffect(() => {
    if (mapRef.current) return
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json',
      center: [77.640, 12.972],
      zoom: 14.5,
      attributionControl: true,
    })
    map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), 'top-right')

    map.on('load', () => {
      // Empty sources for now; we fill them as props arrive.
      map.addSource('network', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
      map.addSource('zones',   { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
      map.addSource('vehicles',{ type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
      map.addSource('pulses',  { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })

      // Two-way roads: subtle grey
      map.addLayer({
        id: 'roads-twoway',
        type: 'line',
        source: 'network',
        filter: ['==', ['get', 'oneway'], false],
        paint: { 'line-color': '#3a4478', 'line-width': 1.6 },
      })

      // One-way roads: brighter, highlighted so the demo reads at a glance
      map.addLayer({
        id: 'roads-oneway',
        type: 'line',
        source: 'network',
        filter: ['all', ['==', ['get', 'oneway'], true], ['!=', ['get', 'is_roundabout'], true]],
        paint: { 'line-color': '#6b7cff', 'line-width': 2.6 },
      })

      // Roundabouts: distinct so the viewer understands they are excluded
      map.addLayer({
        id: 'roads-roundabout',
        type: 'line',
        source: 'network',
        filter: ['==', ['get', 'is_roundabout'], true],
        paint: { 'line-color': '#8a6bff', 'line-width': 2.6, 'line-dasharray': [2, 2] },
      })

      // Direction arrows for one-way roads (using symbol placement along line)
      map.addLayer({
        id: 'oneway-arrows',
        type: 'symbol',
        source: 'network',
        filter: ['all', ['==', ['get', 'oneway'], true], ['!=', ['get', 'is_roundabout'], true]],
        layout: {
          'symbol-placement': 'line',
          'symbol-spacing': 80,
          'text-field': '▶',
          'text-size': 12,
          'text-keep-upright': false,
        },
        paint: { 'text-color': '#7fb3ff', 'text-halo-color': '#0b1020', 'text-halo-width': 1 },
      })

      // Construction polygons
      map.addLayer({
        id: 'zones-fill',
        type: 'fill',
        source: 'zones',
        paint: { 'fill-color': '#ffb454', 'fill-opacity': 0.18 },
      })
      map.addLayer({
        id: 'zones-line',
        type: 'line',
        source: 'zones',
        paint: { 'line-color': '#ffb454', 'line-width': 1.6, 'line-dasharray': [3, 2] },
      })

      // Alert pulses – drawn as concentric circles
      map.addLayer({
        id: 'pulses-outer',
        type: 'circle',
        source: 'pulses',
        paint: {
          'circle-radius': 22,
          'circle-color': ['match', ['get', 'severity'],
            'dangerous_wrong_way', '#ff6b6b',
            'contextual_diversion', '#ffb454',
            '#6b7cff'],
          'circle-opacity': 0.15,
        },
      })
      map.addLayer({
        id: 'pulses-inner',
        type: 'circle',
        source: 'pulses',
        paint: {
          'circle-radius': 10,
          'circle-color': ['match', ['get', 'severity'],
            'dangerous_wrong_way', '#ff6b6b',
            'contextual_diversion', '#ffb454',
            '#6b7cff'],
          'circle-opacity': 0.55,
          'circle-stroke-width': 1,
          'circle-stroke-color': '#ffffff',
        },
      })

      // Vehicles – triangle symbol rotated by heading
      map.addLayer({
        id: 'vehicles-layer',
        type: 'symbol',
        source: 'vehicles',
        layout: {
          'text-field': '▲',
          'text-size': 18,
          'text-rotate': ['get', 'heading'],
          'text-rotation-alignment': 'map',
          'text-allow-overlap': true,
          'text-offset': [0, 0],
        },
        paint: {
          'text-color': ['match', ['get', 'state'],
            'dangerous', '#ff6b6b',
            'contextual', '#ffb454',
            '#6ce5a3'],
          'text-halo-color': '#0b1020',
          'text-halo-width': 2,
        },
      })

      map.addLayer({
        id: 'vehicle-labels',
        type: 'symbol',
        source: 'vehicles',
        layout: {
          'text-field': ['get', 'label'],
          'text-size': 10,
          'text-offset': [0, 1.2],
          'text-allow-overlap': false,
        },
        paint: { 'text-color': '#c5cae9', 'text-halo-color': '#0b1020', 'text-halo-width': 1 },
      })
    })

    mapRef.current = map
    return () => { map.remove(); mapRef.current = null }
  }, [])

  // ---- network ----
  useEffect(() => {
    const map = mapRef.current
    if (!map || !network) return
    const apply = () => {
      const src = map.getSource('network')
      if (src) {
        src.setData(network)
        // Fit to network once we know where it is
        if (network.features?.length) {
          const b = new maplibregl.LngLatBounds()
          for (const f of network.features.slice(0, 400)) {
            const coords = f.geometry?.coordinates || []
            for (const c of coords) b.extend(c)
          }
          if (!b.isEmpty()) map.fitBounds(b, { padding: 40, duration: 400 })
        }
      }
    }
    if (map.isStyleLoaded()) apply()
    else map.once('load', apply)
  }, [network])

  // ---- zones ----
  useEffect(() => {
    const map = mapRef.current
    if (!map || !zones) return
    const apply = () => {
      const src = map.getSource('zones')
      if (src) src.setData(zones)
    }
    if (map.isStyleLoaded()) apply()
    else map.once('load', apply)
  }, [zones])

  // ---- vehicles ----
  useEffect(() => {
    const map = mapRef.current
    if (!map || !vehicles) return
    const features = Object.entries(vehicles).map(([vid, v]) => ({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [v.lon, v.lat] },
      properties: {
        label: vid,
        heading: v.heading || 0,
        state: v.state || 'normal',
      },
    }))
    const data = { type: 'FeatureCollection', features }
    const apply = () => {
      const src = map.getSource('vehicles')
      if (src) src.setData(data)
    }
    if (map.isStyleLoaded()) apply()
    else map.once('load', apply)
  }, [vehicles])

  // ---- alert pulses ----
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    const features = (alertPulses || []).map(a => ({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [a.lon, a.lat] },
      properties: { severity: a.severity },
    }))
    const data = { type: 'FeatureCollection', features }
    const apply = () => {
      const src = map.getSource('pulses')
      if (src) src.setData(data)
    }
    if (map.isStyleLoaded()) apply()
    else map.once('load', apply)
  }, [alertPulses])

  return (
    <div className="map-wrap">
      <div ref={containerRef} style={{ position: 'absolute', inset: 0 }} />
      <div className="legend">
        <div><span className="swatch" style={{ background:'#6b7cff' }}/>one-way road</div>
        <div><span className="swatch" style={{ background:'#8a6bff' }}/>roundabout (excluded)</div>
        <div><span className="swatch" style={{ background:'#ffb454' }}/>construction zone</div>
        <div><span className="swatch" style={{ background:'#6ce5a3' }}/>vehicle ok</div>
        <div><span className="swatch" style={{ background:'#ff6b6b' }}/>dangerous wrong-way</div>
      </div>
    </div>
  )
}
