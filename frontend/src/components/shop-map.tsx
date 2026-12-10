import { useEffect, useRef } from 'react'
import {
  Map as MapLibreMap,
  NavigationControl,
  setWorkerUrl,
  type GeoJSONSource,
  type MapLayerMouseEvent,
} from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import 'maplibre-gl/dist/maplibre-gl.css'

import type { ShopCollection, ShopProps } from '@/lib/api'

// The bundler emits the worker as a separate file, so tell MapLibre where it is.
setWorkerUrl(workerUrl)

const SOURCE = 'shops'
const SEOUL_CENTER: [number, number] = [126.978, 37.5665]

type Props = {
  styleUrl: string
  shops: ShopCollection
  onSelect: (shop: ShopProps | null) => void
}

export function ShopMap({ styleUrl, shops, onSelect }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibreMap | null>(null)
  const latest = useRef(shops)
  const select = useRef(onSelect)

  useEffect(() => {
    select.current = onSelect
  }, [onSelect])

  useEffect(() => {
    if (!container.current) return
    const m = new MapLibreMap({
      container: container.current,
      style: styleUrl,
      center: SEOUL_CENTER,
      zoom: 10.5,
    })
    m.addControl(new NavigationControl(), 'top-right')
    m.on('load', () => {
      m.addSource(SOURCE, { type: 'geojson', data: latest.current })
      m.addLayer({
        id: SOURCE,
        type: 'circle',
        source: SOURCE,
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 10, 5, 16, 10],
          'circle-color': '#e8590c',
          'circle-opacity': 0.85,
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.5,
        },
      })
      m.on('click', SOURCE, (e: MapLayerMouseEvent) => {
        const f = e.features?.[0]
        select.current(f ? (f.properties as ShopProps) : null)
      })
      m.on('mouseenter', SOURCE, () => (m.getCanvas().style.cursor = 'pointer'))
      m.on('mouseleave', SOURCE, () => (m.getCanvas().style.cursor = ''))
    })
    map.current = m
    return () => {
      m.remove()
      map.current = null
    }
  }, [styleUrl])

  useEffect(() => {
    latest.current = shops
    const source = map.current?.getSource(SOURCE) as GeoJSONSource | undefined
    source?.setData(shops)
  }, [shops])

  return <div ref={container} className="h-full w-full" />
}
