import type { FeatureCollection, LineString, MultiLineString, MultiPolygon, Point, Polygon } from 'geojson'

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

async function getJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, { signal })
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`)
  return res.json() as Promise<T>
}

export type AppConfig = {
  map_style_url: string
  flow_default_start_year: number
  start_year: number
  end_year: number
  groups: string[]
}

export type DistrictMetric = {
  trdar_cd: string
  open_start: number
  opened: number
  closed: number
  open_end: number
  net: number
  open_rate: number | null
  close_rate: number | null
  avg_age_open: number | null
  avg_life_closed: number | null
  stage: string | null
}

export type DistrictProps = { trdar_cd: string; name: string; kind: string; gu: string }
export type DistrictCollection = FeatureCollection<Polygon | MultiPolygon, DistrictProps>

export type DistrictTrend = {
  district: DistrictProps & { dong: string; area_m2: string }
  trend: (DistrictMetric & { year: number })[]
  seoul: (DistrictMetric & { year: number })[]
  mix: { year: number; base_year: number; groups: { grp: string; now: number; before: number }[] }
}

export const fetchConfig = () => getJson<AppConfig>('/api/config')

export type RegionGeo = {
  outline: Polygon | MultiPolygon
  mask: Polygon | MultiPolygon
  gu: FeatureCollection<LineString | MultiLineString, { name: string }>
  bounds: [number, number, number, number]
}

export const fetchRegionGeo = () => getJson<RegionGeo>('/api/region/geo')

export const fetchDistrictGeo = () => getJson<DistrictCollection>('/api/districts/geo')

export const fetchDistrictMetrics = (year: number, grp: string, signal?: AbortSignal) =>
  getJson<DistrictMetric[]>(`/api/districts/metrics?year=${year}&grp=${encodeURIComponent(grp)}`, signal)

export const fetchDistrictTrend = (cd: string, year: number, grp: string, signal?: AbortSignal) =>
  getJson<DistrictTrend>(`/api/districts/${cd}/trend?year=${year}&grp=${encodeURIComponent(grp)}`, signal)

export const fetchDistrictShops = (cd: string, at: string, signal?: AbortSignal) =>
  getJson<ShopCollection>(`/api/districts/${cd}/shops?at=${at}`, signal)

export const fetchSpotHistory = (key: string, signal?: AbortSignal) =>
  getJson<SpotShop[]>(`/api/places/history?key=${encodeURIComponent(key)}`, signal)
