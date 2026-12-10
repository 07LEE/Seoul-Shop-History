import { useEffect, useRef, useState } from 'react'
import {
  Map as MapLibreMap,
  NavigationControl,
  setWorkerUrl,
  type ExpressionSpecification,
  type GeoJSONSource,
  type MapLayerMouseEvent,
} from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import 'maplibre-gl/dist/maplibre-gl.css'

import type { DistrictCollection, DistrictProps, RegionGeo, ShopCollection, ShopProps } from '@/lib/api'

// The bundler emits the worker as a separate file, so tell MapLibre where it is.
setWorkerUrl(workerUrl)

const DISTRICTS = 'districts'
const SHOPS = 'shops'
const MASK = 'region-mask'
const GU = 'region-gu'
const OUTLINE = 'region-outline'
const NONE = 'rgba(0,0,0,0)'

export type DistrictState = { id: number; value?: number | null; stage?: string | null }

type Props = {
  styleUrl: string
  districts: DistrictCollection
  region: RegionGeo
  states: DistrictState[]
  fillColor: ExpressionSpecification
  selectedId: number | null
  shops: ShopCollection | null
  onSelectDistrict: (d: DistrictProps | null) => void
  onSelectShop: (s: ShopProps) => void
}

function bounds(geom: GeoJSON.Geometry): [[number, number], [number, number]] | null {
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity
  const walk = (c: unknown): void => {
    if (Array.isArray(c) && typeof c[0] === 'number') {
      const [x, y] = c as number[]
      minX = Math.min(minX, x); minY = Math.min(minY, y); maxX = Math.max(maxX, x); maxY = Math.max(maxY, y)
    } else if (Array.isArray(c)) c.forEach(walk)
  }
  if ('coordinates' in geom) walk(geom.coordinates)
  return Number.isFinite(minX) ? [[minX, minY], [maxX, maxY]] : null
}

export function FlowMap({ styleUrl, districts, region, states, fillColor, selectedId, shops, onSelectDistrict, onSelectShop }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibreMap | null>(null)
  const [ready, setReady] = useState(false)
  const handlers = useRef({ onSelectDistrict, onSelectShop })

  useEffect(() => {
    handlers.current = { onSelectDistrict, onSelectShop }
  }, [onSelectDistrict, onSelectShop])

  useEffect(() => {
    if (!container.current) return
    const [w, s, e, n] = region.bounds
    const m = new MapLibreMap({
      container: container.current, style: styleUrl,
      bounds: [[w, s], [e, n]], maxBounds: [[w, s], [e, n]],
    })
    m.addControl(new NavigationControl(), 'top-right')
    m.on('load', () => {
      // Dim everything outside Seoul and draw the Seoul outline and gu boundaries.
      m.addSource(MASK, { type: 'geojson', data: { type: 'Feature', geometry: region.mask, properties: {} } })
      m.addLayer({ id: MASK, type: 'fill', source: MASK, paint: { 'fill-color': '#e9ecef', 'fill-opacity': 0.85 } })
      m.addSource(DISTRICTS, { type: 'geojson', data: districts })
      m.addLayer({ id: `${DISTRICTS}-fill`, type: 'fill', source: DISTRICTS, paint: { 'fill-color': NONE, 'fill-opacity': 0.8 } })
      m.addLayer({
        id: `${DISTRICTS}-line`, type: 'line', source: DISTRICTS,
        paint: { 'line-color': '#495057', 'line-width': ['interpolate', ['linear'], ['zoom'], 10, 0.2, 15, 1], 'line-opacity': 0.5 },
      })
      m.addLayer({
        id: `${DISTRICTS}-selected`, type: 'line', source: DISTRICTS, filter: ['==', ['id'], -1],
        paint: { 'line-color': '#212529', 'line-width': 2.5 },
      })
      m.addSource(GU, { type: 'geojson', data: region.gu })
      m.addLayer({
        id: GU, type: 'line', source: GU,
        paint: { 'line-color': '#343a40', 'line-width': ['interpolate', ['linear'], ['zoom'], 10, 0.6, 15, 1.5], 'line-opacity': 0.45 },
      })
      m.addSource(OUTLINE, { type: 'geojson', data: { type: 'Feature', geometry: region.outline, properties: {} } })
      m.addLayer({ id: OUTLINE, type: 'line', source: OUTLINE, paint: { 'line-color': '#212529', 'line-width': 2 } })
      m.addSource(SHOPS, { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
      m.addLayer({
        id: SHOPS, type: 'circle', source: SHOPS,
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 13, 2.5, 17, 6],
          'circle-color': '#212529', 'circle-stroke-color': '#ffffff', 'circle-stroke-width': 1,
        },
      })

      m.on('click', (e: MapLayerMouseEvent) => {
        const shop = m.queryRenderedFeatures(e.point, { layers: [SHOPS] })[0]
        if (shop) return handlers.current.onSelectShop(shop.properties as ShopProps)
        const d = m.queryRenderedFeatures(e.point, { layers: [`${DISTRICTS}-fill`] })[0]
        handlers.current.onSelectDistrict(d ? (d.properties as DistrictProps) : null)
      })
      for (const layer of [SHOPS, `${DISTRICTS}-fill`]) {
        m.on('mouseenter', layer, () => (m.getCanvas().style.cursor = 'pointer'))
        m.on('mouseleave', layer, () => (m.getCanvas().style.cursor = ''))
      }
      setReady(true)
    })
    map.current = m
    return () => {
      m.remove()
      map.current = null
      setReady(false)
    }
  }, [styleUrl, districts, region])

  useEffect(() => {
    const m = map.current
    if (!ready || !m) return
    m.removeFeatureState({ source: DISTRICTS })
    for (const s of states) m.setFeatureState({ source: DISTRICTS, id: s.id }, { value: s.value ?? null, stage: s.stage ?? null })
  }, [ready, states])

  useEffect(() => {
    if (ready) map.current?.setPaintProperty(`${DISTRICTS}-fill`, 'fill-color', fillColor)
  }, [ready, fillColor])

  useEffect(() => {
    const m = map.current
    if (!ready || !m) return
    m.setFilter(`${DISTRICTS}-selected`, ['==', ['id'], selectedId ?? -1])
    if (selectedId === null) return
    const f = districts.features.find((x) => x.id === selectedId)
    const b = f && bounds(f.geometry)
    if (b) m.fitBounds(b, { padding: 80, maxZoom: 16, duration: 600 })
  }, [ready, selectedId, districts])

  useEffect(() => {
    if (!ready) return
    const source = map.current?.getSource(SHOPS) as GeoJSONSource | undefined
    source?.setData(shops ?? { type: 'FeatureCollection', features: [] })
  }, [ready, shops])

  return <div ref={container} className="h-full w-full" />
}
