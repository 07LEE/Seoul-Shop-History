import { forwardRef, useEffect, useImperativeHandle, useRef } from 'react'
import {
  Map as MapLibreMap,
  NavigationControl,
  setWorkerUrl,
  type ExpressionSpecification,
  type GeoJSONSource,
  type PaddingOptions,
} from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import 'maplibre-gl/dist/maplibre-gl.css'
import { cellToBoundary } from 'h3-js'

import type { DistrictCollection, LngLat, Pair, RegionGeo, ShopCollection, ShopProps } from '@/lib/api'
import { DOWN, UP, rgb } from '@/lib/format'

setWorkerUrl(workerUrl)

const TWEEN_MS = 600
// Values are scaled to -1..1 by this quantile of their sizes, so a few extremes don't wash out the rest.
const SCALE_QUANTILE = 0.97
const SCALE_MIN = 3
const EMPTY: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] }

export type Layer = 'dist' | `r${number}`
export type HoverInfo = { layer: Layer; key: string; x: number; y: number }

export type HexMapHandle = {
  /** Color one layer by [key, value] pairs and fade out what was shown before. */
  show: (layer: Layer, pairs: Pair[], minScale?: number) => void
  /** Which layers are visible, each with an optional zoom range. */
  layers: (visible: Record<string, number[]>) => void
  fitSeoul: (padding: PaddingOptions, zoomIn: number, duration: number) => void
  flyTo: (center: LngLat, zoom: number, padding: PaddingOptions, duration: number) => void
  points: (points: { name: string; center: LngLat }[]) => void
  select: (geometry: GeoJSON.Geometry | null) => void
  shops: (shops: ShopCollection | null) => void
  zoom: () => number
}

type Props = {
  styleUrl: string
  region: RegionGeo
  districts: DistrictCollection
  cells: Record<number, string[]>
  maxBoundsPad: [number, number]
  onReady: () => void
  onHover: (h: HoverInfo | null) => void
  onClick: (layer: Layer, key: string) => void
  onShop: (s: ShopProps) => void
  onZoom: (z: number) => void
}

const hexes = (cells: string[]): GeoJSON.FeatureCollection => ({
  type: 'FeatureCollection',
  features: cells.map((cell, i) => ({
    type: 'Feature', id: i, properties: { key: cell },
    geometry: { type: 'Polygon', coordinates: [cellToBoundary(cell, true)] },
  })),
})

export const HexMap = forwardRef<HexMapHandle, Props>(function HexMap(
  { styleUrl, region, districts, cells, maxBoundsPad, onReady, onHover, onClick, onShop, onZoom }, ref,
) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibreMap | null>(null)
  const handlers = useRef({ onReady, onHover, onClick, onShop, onZoom })
  // Per layer: feature keys in id order, and the values now drawn.
  const keys = useRef<Record<string, string[]>>({})
  const shown = useRef<Record<string, Float32Array>>({})
  const tween = useRef(0)

  useEffect(() => {
    handlers.current = { onReady, onHover, onClick, onShop, onZoom }
  }, [onReady, onHover, onClick, onShop, onZoom])

  useEffect(() => {
    if (!container.current) return
    const [w, s, e, n] = region.bounds
    const [padX, padY] = maxBoundsPad
    const m = new MapLibreMap({
      container: container.current, style: styleUrl, bounds: [[w, s], [e, n]],
      maxBounds: [[w - padX, s - padY], [e + padX, n + padY]], attributionControl: { compact: true },
    })
    m.addControl(new NavigationControl({ showCompass: false }), 'bottom-right')
    m.on('load', () => {
      // Place names would cover the colored cells, so the base map keeps only roads and water.
      for (const l of m.getStyle().layers) if (l.type === 'symbol') m.setLayoutProperty(l.id, 'visibility', 'none')
      m.addSource('mask', { type: 'geojson', data: { type: 'Feature', geometry: region.mask, properties: {} } })
      m.addLayer({ id: 'mask', type: 'fill', source: 'mask', paint: { 'fill-color': '#faf9f6', 'fill-opacity': 0.8 } })
      const c = ['coalesce', ['feature-state', 'c'], 0] as unknown as ExpressionSpecification
      const paint = {
        'fill-color': ['case', ['>=', c, 0], rgb(UP), rgb(DOWN)] as unknown as ExpressionSpecification,
        'fill-opacity': ['interpolate', ['linear'], ['abs', c], 0, 0, 0.12, 0.1, 1, 0.82] as unknown as ExpressionSpecification,
        'fill-outline-color': 'rgba(0,0,0,0)',
      }
      for (const [res, list] of Object.entries(cells)) {
        const id = `r${res}`
        keys.current[id] = list
        m.addSource(id, { type: 'geojson', data: hexes(list) })
        m.addLayer({ id, type: 'fill', source: id, paint, layout: { visibility: 'none' } })
      }
      keys.current.dist = districts.features.map((f) => f.properties.trdar_cd)
      m.addSource('dist', { type: 'geojson', data: { ...districts, features: districts.features.map((f, i) => ({ ...f, id: i })) } })
      m.addLayer({ id: 'dist', type: 'fill', source: 'dist', paint, layout: { visibility: 'none' } })
      m.addSource('gu', { type: 'geojson', data: region.gu })
      m.addLayer({ id: 'gu', type: 'line', source: 'gu', paint: { 'line-color': '#c9c5bc', 'line-width': 0.7 } })
      m.addSource('outline', { type: 'geojson', data: { type: 'Feature', geometry: region.outline, properties: {} } })
      m.addLayer({ id: 'outline', type: 'line', source: 'outline', paint: { 'line-color': '#9c988f', 'line-width': 1.1 } })
      m.addSource('pts', { type: 'geojson', data: EMPTY })
      m.addLayer({ id: 'pts-glow', type: 'circle', source: 'pts', paint: { 'circle-color': rgb(UP), 'circle-radius': 18, 'circle-opacity': 0.2, 'circle-blur': 0.6 } })
      m.addLayer({ id: 'pts', type: 'circle', source: 'pts', paint: { 'circle-color': rgb(UP), 'circle-radius': 5.5, 'circle-stroke-color': '#fff', 'circle-stroke-width': 1.5 } })
      m.addLayer({
        id: 'pts-label', type: 'symbol', source: 'pts',
        layout: { 'text-field': ['get', 'name'], 'text-size': 13, 'text-offset': [0, 1.2], 'text-anchor': 'top', 'text-font': ['Noto Sans Regular'] },
        paint: { 'text-color': '#8f4c22', 'text-halo-color': 'rgba(250,249,246,.95)', 'text-halo-width': 1.5 },
      })
      m.addSource('sel', { type: 'geojson', data: EMPTY })
      m.addLayer({ id: 'sel', type: 'line', source: 'sel', paint: { 'line-color': '#2b2a27', 'line-width': 2 } })
      m.addSource('shops', { type: 'geojson', data: EMPTY })
      m.addLayer({
        id: 'shops', type: 'circle', source: 'shops',
        paint: { 'circle-radius': ['interpolate', ['linear'], ['zoom'], 13, 2.5, 17, 6], 'circle-color': '#2b2a27', 'circle-stroke-color': '#fff', 'circle-stroke-width': 1 },
      })

      const fills = Object.keys(keys.current)
      m.on('mousemove', (e) => {
        const f = m.queryRenderedFeatures(e.point, { layers: fills.filter((l) => m.getLayoutProperty(l, 'visibility') !== 'none') })[0]
        m.getCanvas().style.cursor = f ? 'pointer' : ''
        handlers.current.onHover(f ? { layer: f.layer.id as Layer, key: String(f.properties.key ?? f.properties.trdar_cd), x: e.originalEvent.clientX, y: e.originalEvent.clientY } : null)
      })
      m.on('mouseout', () => handlers.current.onHover(null))
      m.on('click', (e) => {
        const shop = m.queryRenderedFeatures(e.point, { layers: ['shops'] })[0]
        if (shop) return handlers.current.onShop(shop.properties as ShopProps)
        const f = m.queryRenderedFeatures(e.point, { layers: fills.filter((l) => m.getLayoutProperty(l, 'visibility') !== 'none') })[0]
        if (f) handlers.current.onClick(f.layer.id as Layer, String(f.properties.key ?? f.properties.trdar_cd))
      })
      m.on('zoomend', () => handlers.current.onZoom(m.getZoom()))
      handlers.current.onReady()
    })
    map.current = m
    return () => {
      cancelAnimationFrame(tween.current)
      m.remove()
      map.current = null
    }
  }, [styleUrl, region, districts, cells, maxBoundsPad])

  useImperativeHandle(ref, () => ({
    show(layer, pairs, minScale = SCALE_MIN) {
      const m = map.current
      const list = keys.current[layer]
      if (!m || !list) return
      const at = new Map(list.map((k, i) => [k, i]))
      const sizes = pairs.map(([, v]) => Math.abs(v)).sort((a, b) => a - b)
      const scale = Math.max(minScale, sizes[Math.floor(sizes.length * SCALE_QUANTILE)] ?? minScale)
      const target = new Float32Array(list.length)
      for (const [k, v] of pairs) {
        const i = at.get(k)
        if (i !== undefined) target[i] = Math.max(-1, Math.min(1, v / scale))
      }
      for (const other of Object.keys(shown.current)) {
        if (other === layer) continue
        shown.current[other].forEach((v, i) => v !== 0 && m.setFeatureState({ source: other, id: i }, { c: 0 }))
        delete shown.current[other]
      }
      const prev = shown.current[layer]
      const from = prev && prev.length === target.length ? prev : new Float32Array(target.length)
      shown.current[layer] = target
      cancelAnimationFrame(tween.current)
      const start = performance.now()
      const step = (now: number) => {
        const t = Math.min(1, (now - start) / TWEEN_MS)
        const ease = t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2
        for (let i = 0; i < target.length; i++) {
          if (from[i] === 0 && target[i] === 0) continue
          m.setFeatureState({ source: layer, id: i }, { c: from[i] + (target[i] - from[i]) * ease })
        }
        if (t < 1) tween.current = requestAnimationFrame(step)
      }
      tween.current = requestAnimationFrame(step)
    },
    layers(visible) {
      const m = map.current
      if (!m) return
      for (const layer of Object.keys(keys.current)) {
        const v = visible[layer]
        m.setLayoutProperty(layer, 'visibility', v ? 'visible' : 'none')
        if (v) m.setLayerZoomRange(layer, v[0], v[1])
      }
    },
    fitSeoul(padding, zoomIn, duration) {
      const m = map.current
      if (!m) return
      const [w, s, e, n] = region.bounds
      const cam = m.cameraForBounds([[w, s], [e, n]], { padding })
      if (cam) m.easeTo({ ...cam, zoom: (cam.zoom ?? m.getZoom()) + zoomIn, padding: 0, duration })
    },
    flyTo(center, zoom, padding, duration) {
      // MapLibre keeps a padding given to flyTo for good, which then fights the pan bounds and pushes Seoul to one side.
      // An offset moves the target the same way for this flight only.
      const { top = 0, bottom = 0, left = 0, right = 0 } = padding
      const offset: [number, number] = [(left - right) / 2, (top - bottom) / 2]
      map.current?.flyTo({ center, zoom, offset, padding: 0, duration })
    },
    points(points) {
      const src = map.current?.getSource('pts') as GeoJSONSource | undefined
      src?.setData({
        type: 'FeatureCollection',
        features: points.map((p) => ({ type: 'Feature', properties: { name: p.name }, geometry: { type: 'Point', coordinates: p.center } })),
      })
    },
    select(geometry) {
      const src = map.current?.getSource('sel') as GeoJSONSource | undefined
      src?.setData(geometry ? { type: 'Feature', geometry, properties: {} } : EMPTY)
    },
    shops(shops) {
      const src = map.current?.getSource('shops') as GeoJSONSource | undefined
      src?.setData(shops ?? EMPTY)
    },
    zoom: () => map.current?.getZoom() ?? 0,
  }), [region])

  // MapLibre styles its container as position: relative, so the full-screen placement goes on a wrapper.
  return (
    <div className="absolute inset-0">
      <div ref={container} className="h-full w-full" />
    </div>
  )
})
