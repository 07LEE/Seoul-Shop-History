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
  survival: { years: number; window_years: number; min_opened: number; few_below: number }
  data: { fetched_on: string; last_record: string; licenses: number; businesses: number; unlocated: number }
  method: { succession_max_gap_days: number; survival_min_days: number; bulk_close_min: number; collect_every_days: number }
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
  mix: {
    year: number
    base_year: number
    groups: GroupShift[]
    unclassified: { group: string; before: number; now: number; of_all_before_pct: number; of_all_now_pct: number; note: string }
  }
}

export type GroupShift = {
  group: string
  before: number
  now: number
  change: number
  share_before_pct: number
  share_now_pct: number
  seoul_share_now_pct: number | null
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

export type LngLat = [number, number]
export type Pair = [string, number]

export type StoryData = {
  year: number
  coarse_res: number
  fine_res: number
  decline: { net: number; grow_from: number; first_down: number; covid: [number, number]; series: [number, number][]; cells: Pair[] }
  spotlight: { name: string; center: LngLat; recent_years: number; recent_net: number; start: number; end: number; frames: Record<string, Pair[]> }
  growth: { group: string; start: number; count_start: number; count_end: number; series: [number, number][]; top: [string, number][]; cells: Pair[] }
  space: {
    start: number; end: number; lots_start: number; lots_end: number; biz_start: number; biz_end: number; share: number
    series: [number, number][]; spread: SpaceCell | null; stack: SpaceCell | null; cells: Pair[]
  }
  survival: {
    years: number; series: [number, number][]; latest: [number, number]; best: [number, number]
    close_rate: number; close_ratio: number; cells: Pair[]
  }
  place: {
    group: string; min_opened: number; start: number; end: number; seoul_rate: number; count: number
    low: { name: string; rate: number }; high: { name: string; rate: number }; p10: number; p90: number; cells: Pair[]
  }
  next: { start: number; end: number; cells: { cell: string; name: string; net: number; center: LngLat }[] }
}

export type SpaceCell = { cell: string; name: string; spread: number; stack: number }

export type CellMetric = { cell: string; name: string; open_start: number; open_end: number; net: number; close_rate: number | null }

export type CellTrend = { cell: string; res: number; name: string; group: string; years: {
  year: number; open_end: number; net: number; close_rate: number | null; lots: number | null; lot_businesses: number | null
}[] }

export type CellSurvival = {
  group: string; start: number; end: number; seoul_rate: number | null; prior: number | null
  cells: { cell: string; name: string; opened: number; rate: number }[]
}

export type CellSurvivalDetail = {
  cell: string; res: number; name: string; start: number; end: number
  groups: { group: string; opened: number; rate: number; seoul_rate: number; few: boolean }[]
}

export type SeoulFlow = {
  group: string
  years: { year: number; opened: number; closed: number; open_end: number; net: number; close_rate: number | null }[]
  months: { month: string; opened: number; closed: number; bulk_closed: number }[]
  survival: { year: number; opened: number; rate: number }[]
}

const q = encodeURIComponent

export const fetchStory = () => getJson<StoryData>('/api/story')

export const fetchSeoulFlow = (grp: string, signal?: AbortSignal) => getJson<SeoulFlow>(`/api/seoul/flow?grp=${q(grp)}`, signal)

export const fetchCellMetrics = (res: number, year: number, grp: string, signal?: AbortSignal) =>
  getJson<CellMetric[]>(`/api/cells/metrics?res=${res}&year=${year}&grp=${q(grp)}`, signal)

export type CellHit = { res: number; cell: string; name: string; open_end: number }

export const fetchCellSearch = (text: string, signal?: AbortSignal) => getJson<CellHit[]>(`/api/cells/search?q=${q(text)}`, signal)

export const fetchCellTrend = (cell: string, grp: string, signal?: AbortSignal) =>
  getJson<CellTrend>(`/api/cells/${cell}/trend?grp=${q(grp)}`, signal)

export const fetchCellSurvival = (grp: string, signal?: AbortSignal) =>
  getJson<CellSurvival>(`/api/cells/survival?grp=${q(grp)}`, signal)

export type CellOutlook = {
  cell: string; res: number; name: string; group: string
  survival: { group: string; opened: number; rate: number; seoul_rate: number; few: boolean } | null
  survival_window: [number, number] | null
  year: number | null; open_end: number | null; open_end_before: number | null; recent_from: number; recent_net: number
  seoul_recent_change: number | null; share: number | null; seoul_share: number | null
  close_rate: number | null; seoul_close_rate: number | null; close_years: [number, number] | null
  years: { year: number; open_end: number; net: number }[]
}

export const fetchCellOutlook = (cell: string, grp: string, signal?: AbortSignal) =>
  getJson<CellOutlook>(`/api/cells/${cell}/outlook?grp=${q(grp)}`, signal)

export const fetchCellSurvivalDetail = (cell: string, signal?: AbortSignal) =>
  getJson<CellSurvivalDetail>(`/api/cells/${cell}/survival`, signal)
