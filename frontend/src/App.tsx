import { useCallback, useEffect, useMemo, useState } from 'react'
import type { ExpressionSpecification } from 'maplibre-gl'
import { Pause, Play } from 'lucide-react'

import { DistrictPanel } from '@/components/district-panel'
import { FlowMap, type DistrictState } from '@/components/flow-map'
import { SpotHistory } from '@/components/spot-history'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Slider } from '@/components/ui/slider'
import {
  fetchConfig,
  fetchDistrictGeo,
  fetchRegionGeo,
  fetchDistrictMetrics,
  fetchDistrictRanking,
  fetchDistrictShops,
  type AppConfig,
  type RegionGeo,
  type DistrictCollection,
  type DistrictMetric,
  type DistrictRanking,
  type DistrictProps,
  type ShopCollection,
  type ShopProps,
} from '@/lib/api'
import { DIVERGING, METRICS, SEQUENTIAL, STAGE_COLORS, colorStops, metricValue, type MetricKey } from '@/lib/metrics'

const PLAY_INTERVAL_MS = 900
const RANKING_SIZE = 5
const NONE = 'rgba(0,0,0,0)'

export default function App() {
  const [config, setConfig] = useState<AppConfig | null>(null)
  const [districts, setDistricts] = useState<DistrictCollection | null>(null)
  const [region, setRegion] = useState<RegionGeo | null>(null)
  const [year, setYear] = useState<number | null>(null)
  const [grp, setGrp] = useState('전체')
  const [metricKey, setMetricKey] = useState<MetricKey>('net')
  const [rows, setRows] = useState<DistrictMetric[]>([])
  const [ranking, setRanking] = useState<DistrictRanking | null>(null)
  const [playing, setPlaying] = useState(false)
  const [selected, setSelected] = useState<DistrictProps | null>(null)
  const [showShops, setShowShops] = useState(false)
  const [shops, setShops] = useState<ShopCollection | null>(null)
  const [selectedShop, setSelectedShop] = useState<ShopProps | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    Promise.all([fetchConfig(), fetchDistrictGeo(), fetchRegionGeo()])
      .then(([c, geo, r]) => {
        setConfig(c)
        setDistricts(geo)
        setRegion(r)
        setYear(c.end_year - 1)
      })
      .catch((e: Error) => setError(e.message))
  }, [])

  useEffect(() => {
    if (year === null) return
    const ctrl = new AbortController()
    fetchDistrictMetrics(year, grp, ctrl.signal)
      .then(setRows)
      .catch((e: Error) => e.name !== 'AbortError' && setError(e.message))
    return () => ctrl.abort()
  }, [year, grp])

  useEffect(() => {
    if (year === null || metricKey === 'stage') return
    const ctrl = new AbortController()
    fetchDistrictRanking(year, grp, metricKey, RANKING_SIZE, ctrl.signal)
      .then(setRanking)
      .catch((e: Error) => e.name !== 'AbortError' && setError(e.message))
    return () => ctrl.abort()
  }, [year, grp, metricKey])

  // Playback: advance one year at a time and stop at the last year.
  useEffect(() => {
    if (!playing || !config) return
    const id = setInterval(() => {
      setYear((y) => {
        if (y === null || y >= config.end_year) {
          setPlaying(false)
          return y
        }
        return y + 1
      })
    }, PLAY_INTERVAL_MS)
    return () => clearInterval(id)
  }, [playing, config])

  const shopsAt = year === null ? null : `${year}-12-31`
  useEffect(() => {
    if (!showShops || !selected || !shopsAt) return
    const ctrl = new AbortController()
    fetchDistrictShops(selected.trdar_cd, shopsAt, ctrl.signal)
      .then(setShops)
      .catch((e: Error) => e.name !== 'AbortError' && setError(e.message))
    return () => ctrl.abort()
  }, [showShops, selected, shopsAt])

  const metric = METRICS.find((m) => m.key === metricKey)!
  const names = useMemo(() => {
    const map = new Map<string, DistrictProps>()
    districts?.features.forEach((f) => map.set(f.properties.trdar_cd, f.properties))
    return map
  }, [districts])

  const { states, fillColor, legend } = useMemo(() => {
    if (metric.kind === 'category') {
      const states: DistrictState[] = rows.map((r) => ({ id: Number(r.trdar_cd), stage: r.stage }))
      const match = ['match', ['coalesce', ['feature-state', 'stage'], ''],
        ...Object.entries(STAGE_COLORS).flat(), NONE] as unknown as ExpressionSpecification
      const counts = Object.keys(STAGE_COLORS).map((s) => ({ label: s, color: STAGE_COLORS[s], n: rows.filter((r) => r.stage === s).length }))
      return { states, fillColor: match, legend: { type: 'category' as const, counts } }
    }
    const valued = rows.map((r) => ({ r, v: metricValue(metric, r) })).filter((x): x is { r: DistrictMetric; v: number } => x.v !== null)
    const states: DistrictState[] = rows.map((r) => ({ id: Number(r.trdar_cd), value: metricValue(metric, r) }))
    const stops = colorStops(metric, valued.map((x) => x.v))
    const colors = metric.kind === 'diverging' ? DIVERGING : SEQUENTIAL
    const fill = ['case', ['==', ['feature-state', 'value'], null], NONE,
      ['interpolate', ['linear'], ['feature-state', 'value'], ...stops.flatMap((s, i) => [s, colors[i]])]] as unknown as ExpressionSpecification
    return { states, fillColor: fill, legend: { type: 'scale' as const, stops, colors } }
  }, [rows, metric])

  const selectDistrict = useCallback((d: DistrictProps | null) => {
    setSelected(d)
    setSelectedShop(null)
    setShops(null)
    if (!d) setShowShops(false)
  }, [])
  const selectByCode = (cd: string) => selectDistrict(names.get(cd) ?? null)

  if (error) return <p className="text-destructive p-4 text-sm">불러오기 실패: {error}</p>
  if (!config || !districts || !region || year === null) return <p className="text-muted-foreground p-4 text-sm">불러오는 중</p>

  const startYear = config.flow_default_start_year
  const seoulNet = rows.reduce((s, r) => s + r.net, 0)
  const fmt = metric.kind === 'category' ? null : metric.format

  return (
    <main className="flex h-svh">
      <aside className="flex w-80 shrink-0 flex-col gap-4 overflow-y-auto border-r p-4">
        <div>
          <h1 className="text-xl font-semibold">골목 흥망사</h1>
          <p className="text-muted-foreground text-sm">인허가 데이터로 보는 서울 음식 상권의 흐름</p>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <Select value={metricKey} onValueChange={(v) => setMetricKey(v as MetricKey)}>
            <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent>
              {METRICS.map((m) => <SelectItem key={m.key} value={m.key}>{m.label}</SelectItem>)}
            </SelectContent>
          </Select>
          <Select value={grp} onValueChange={setGrp}>
            <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent>
              {config.groups.map((g) => <SelectItem key={g} value={g}>{g}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
        <p className="text-muted-foreground -mt-2 text-xs">{metric.description}</p>

        <Card size="sm">
          <CardHeader>
            <CardTitle className="flex items-center justify-between">
              <span>{year}년</span>
              <Button
                variant="outline"
                size="sm"
                aria-label={playing ? '멈춤' : '재생'}
                onClick={() => {
                  if (!playing && year >= config.end_year) setYear(startYear)
                  setPlaying(!playing)
                }}
              >
                {playing ? <Pause /> : <Play />}
              </Button>
            </CardTitle>
            <CardDescription>
              상권 안 순증감 {seoulNet > 0 ? '+' : ''}{seoulNet.toLocaleString('ko-KR')}곳
              {year === config.end_year && ' (올해는 아직 진행 중)'}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Slider min={startYear} max={config.end_year} step={1} value={[year]} onValueChange={([v]) => { setPlaying(false); setYear(v) }} />
            <div className="text-muted-foreground mt-2 flex justify-between text-xs">
              <span>{startYear}</span>
              <span>{config.end_year}</span>
            </div>
          </CardContent>
        </Card>

        {ranking && fmt && metric.kind !== 'category' && (
          <Card size="sm">
            <CardHeader><CardTitle>{metric.label} 순위</CardTitle></CardHeader>
            <CardContent className="flex flex-col gap-3 text-sm">
              {[{ title: '높은 상권', list: ranking.top }, { title: '낮은 상권', list: ranking.bottom }].map(({ title, list }) => (
                <div key={title}>
                  <p className="text-muted-foreground mb-1 text-xs">{title}</p>
                  <ol className="flex flex-col gap-0.5">
                    {list.map((r) => (
                      <li key={r.trdar_cd}>
                        <button className="flex w-full justify-between text-left hover:underline" onClick={() => selectByCode(r.trdar_cd)}>
                          <span className="truncate">{r.name}</span>
                          <span className="shrink-0 pl-2">{fmt(r.value)}</span>
                        </button>
                      </li>
                    ))}
                  </ol>
                </div>
              ))}
            </CardContent>
          </Card>
        )}

        <p className="text-muted-foreground mt-auto text-xs">
          서울시 일반·휴게음식점 인허가 데이터를 상권 영역 {districts.features.length.toLocaleString('ko-KR')}개로 집계. 주인만 바뀐 재인허가는 한 영업으로 셈.
        </p>
      </aside>

      <section className="relative flex-1">
        <FlowMap
          styleUrl={config.map_style_url}
          districts={districts}
          region={region}
          states={states}
          fillColor={fillColor}
          selectedId={selected ? Number(selected.trdar_cd) : null}
          shops={showShops ? shops : null}
          onSelectDistrict={selectDistrict}
          onSelectShop={setSelectedShop}
        />

        <div className="bg-background/90 absolute bottom-8 left-3 rounded-md border p-2 text-xs shadow-sm">
          <p className="mb-1 font-medium">{metric.label}{grp !== '전체' && ` · ${grp}`}</p>
          {legend.type === 'category' ? (
            <ul className="flex flex-col gap-0.5">
              {legend.counts.map((c) => (
                <li key={c.label} className="flex items-center gap-1.5">
                  <span className="inline-block size-3 rounded-sm" style={{ backgroundColor: c.color }} />
                  {c.label} {c.n}
                </li>
              ))}
            </ul>
          ) : (
            <div>
              <div className="h-2.5 w-48 rounded-sm" style={{ background: `linear-gradient(to right, ${legend.colors.join(',')})` }} />
              <div className="text-muted-foreground mt-0.5 flex w-48 justify-between">
                <span>{fmt?.(legend.stops[0])}</span>
                <span>{fmt?.(legend.stops[legend.stops.length - 1])}</span>
              </div>
            </div>
          )}
        </div>

        {selected && (
          <div className="absolute top-3 right-14 bottom-8 flex w-80 flex-col gap-3">
            <DistrictPanel
              trdarCd={selected.trdar_cd}
              year={year}
              grp={grp}
              startYear={startYear}
              showShops={showShops}
              shopCount={showShops && shops ? shops.features.length : null}
              onYear={(y) => { setPlaying(false); setYear(y) }}
              onToggleShops={() => setShowShops((s) => !s)}
              onClose={() => selectDistrict(null)}
            />
            {selectedShop && (
              <Card size="sm" className="shrink-0">
                <CardHeader>
                  <CardTitle>{selectedShop.name ?? '이름 없음'}</CardTitle>
                  <CardDescription>{selectedShop.address}</CardDescription>
                </CardHeader>
                <CardContent className="flex gap-2 text-sm">
                  {selectedShop.uptae && <Badge variant="secondary">{selectedShop.uptae}</Badge>}
                  <span>{selectedShop.opened_on} ~ {selectedShop.closed_on ?? '영업 중'}</span>
                </CardContent>
              </Card>
            )}
            {selectedShop?.jibun_key && <SpotHistory jibunKey={selectedShop.jibun_key} selectedId={selectedShop.id} />}
          </div>
        )}
      </section>
    </main>
  )
}
