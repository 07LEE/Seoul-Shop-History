import type { FeatureCollection, Point } from 'geojson'

export type ShopProps = {
  id: string
  name: string | null
  uptae: string | null
  status: string | null
  opened_on: string | null
  closed_on: string | null
  address: string | null
  jibun_key: string | null
}

export type SpotShop = {
  id: string
  name: string | null
  uptae: string | null
  status: string | null
  opened_on: string | null
  closed_on: string | null
  years: number | null
}

export type ShopCollection = FeatureCollection<Point, ShopProps>

export type Period = { start: string | null; end: string | null; total: number }

async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, { signal })
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`)
  return res.json() as Promise<T>
}

export const fetchConfig = () => getJson<{ map_style_url: string }>('/api/config')

export const fetchPeriod = () => getJson<Period>('/api/shops/period')

export const fetchShops = (at: string, signal?: AbortSignal) =>
  getJson<ShopCollection>(`/api/shops?at=${at}`, signal)

export const fetchSpotHistory = (key: string, signal?: AbortSignal) =>
  getJson<SpotShop[]>(`/api/places/history?key=${encodeURIComponent(key)}`, signal)
