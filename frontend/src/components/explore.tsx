import { useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from 'react'
import { cellToBoundary, cellToLatLng } from 'h3-js'
import { Pause, Play, X } from 'lucide-react'

import { DistrictPanel } from '@/components/district-panel'
import type { HexMapHandle, HoverInfo } from '@/components/hex-map'
import { MonthTimeline, SignedArea } from '@/components/mini-charts'
import { CompareCard, OutlookRows } from '@/components/outlook'
import { useOutlook } from '@/lib/use-outlook'
import { SearchBox } from '@/components/search-box'
import { SpotHistory } from '@/components/spot-history'
import { edge } from '@/lib/slides'
import {
  fetchCellMetrics,
  fetchCellSurvival,
  fetchCellSurvivalDetail,
  fetchCellTrend,
  fetchDistrictMetrics,
  fetchDistrictShops,
  fetchSeoulFlow,
  type CellMetric,
  type CellSurvival,
  type CellSurvivalDetail,
  type CellTrend,
  type DistrictCollection,
  type DistrictMetric,
  type SeoulFlow,
  type ShopCollection,
  type ShopProps,
} from '@/lib/api'
import { DOWN, UP, num, pct, rgb, signed } from '@/lib/format'
import { writeExplore, type ExploreState, type Metric, type Selected, type Unit } from '@/lib/url'

export type { Metric }
export type Tip = { x: number; y: number; content: ReactNode } | null

const ALL = '전체'
const PLAY_MS = 1100
// Above this zoom the finer cells are shown.
const FINE_ZOOM = 12.3
const RECENT_YEARS = 10
// Zoom when jumping to a searched cell (below FINE_ZOOM so its own cell layer shows) or district.
const CELL_ZOOM = 12
const DISTRICT_ZOOM = 14

type District = DistrictCollection['features'][number]

/** Middle of a district's bounding box. */
function districtCenter(d: District): [number, number] {
  const pts = (d.geometry.type === 'Polygon' ? [d.geometry.coordinates] : d.geometry.coordinates).flat(2)
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1])
  return [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2]
}

type Props = {
  mapRef: RefObject<HexMapHandle | null>
  ready: boolean
  mobile: boolean
  groups: string[]
  startYear: number
  lastYear: number
  coarse: number
  fine: number
  survivalYears: number
  survivalFewBelow: number
  districts: DistrictCollection
  init: Pick<ExploreState, 'metric' | 'grp'> & Partial<ExploreState>
  hover: HoverInfo | null
  click: (Selected & { n: number }) | null
  zoom: number
  shop: ShopProps | null
  onTip: (t: Tip) => void
  /** Where the data comes from, under the controls. */
  source: ReactNode
  onBack: () => void
}

function Seg<T extends string>({ value, options, onChange }: { value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return (
    <div className="inline-flex gap-0.5 rounded-[9px] bg-black/5 p-0.5">
      {options.map(([v, label]) => (
        <button key={v} onClick={() => onChange(v)}
          className={`cursor-pointer rounded-[7px] px-3 py-[7px] text-[13px] sm:py-[5px] ${v === value ? 'bg-white text-[#2b2a27] shadow-sm' : 'text-muted-foreground'}`}>
          {label}
        </button>
      ))}
    </div>
  )
}

export function Explore(p: Props) {
  const { mapRef, ready, mobile, coarse, fine, districts } = p
  const [metric, setMetric] = useState<Metric>(p.init.metric)
  const [unit, setUnit] = useState<Unit>(p.init.unit ?? 'grid')
  const [grp, setGrp] = useState(p.init.grp)
  const [year, setYear] = useState(p.init.year ?? p.lastYear)
  const [playing, setPlaying] = useState(false)
  const [selected, setSelected] = useState<Selected | null>(p.init.sel ?? null)
  // A cell kept aside to compare with the next one picked.
  const [cmp, setCmp] = useState<string | null>(p.init.cmp ?? null)
  const [flow, setFlow] = useState<SeoulFlow | null>(null)
  const [cellRows, setCellRows] = useState<CellMetric[]>([])
  const [distRows, setDistRows] = useState<DistrictMetric[]>([])
  const [surv, setSurv] = useState<CellSurvival | null>(null)
  const [showShops, setShowShops] = useState(false)
  const [shops, setShops] = useState<ShopCollection | null>(null)
  const [error, setError] = useState<string | null>(null)
  const res = p.zoom >= FINE_ZOOM ? fine : coarse

  // Keep the picked place clear of the detail panel: below the map on a phone (up to 60% of the height), right on a wide screen.
  const pad = mobile ? { top: 130, bottom: Math.round(innerHeight * 0.6), left: 10, right: 10 } : { top: 90, bottom: 110, left: 30, right: 300 }
  const flyToCell = (cell: string) => { const [lat, lng] = cellToLatLng(cell); mapRef.current?.flyTo([lng, lat], CELL_ZOOM, pad, 900) }
  const flyToDistrict = (d: District) => mapRef.current?.flyTo(districtCenter(d), DISTRICT_ZOOM, pad, 900)

  // When the screen opens: the shared selection, or else all of Seoul, in view.
  const initSel = useRef(p.init.sel)
  useEffect(() => {
    if (!ready) return
    mapRef.current?.points([])
    const sel = initSel.current
    const dist = sel?.layer === 'dist' ? districts.features.find((f) => f.properties.trdar_cd === sel.key) : undefined
    if (dist) flyToDistrict(dist)
    else if (sel && sel.layer !== 'dist') flyToCell(sel.key)
    else mapRef.current?.fitSeoul(mobile ? { top: 110, bottom: 96, left: 10, right: 10 } : { top: 70, bottom: 110, left: 30, right: 30 }, mobile ? 0.45 : 0, 1000)
    // Only when the map gets ready: later picks move the map themselves.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, mobile, mapRef, districts])

  useEffect(() => writeExplore({ metric, unit, grp, year, sel: selected, cmp }), [metric, unit, grp, year, selected, cmp])

  // Escape closes the open detail.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && !(e.target instanceof HTMLInputElement) && setSelected(null)
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [])

  useEffect(() => {
    const ctrl = new AbortController()
    fetchSeoulFlow(grp, ctrl.signal).then(setFlow).catch((e: Error) => e.name !== 'AbortError' && setError(e.message))
    return () => ctrl.abort()
  }, [grp])

  useEffect(() => {
    const ctrl = new AbortController()
    const fail = (e: Error) => e.name !== 'AbortError' && setError(e.message)
    if (metric === 'surv') fetchCellSurvival(grp, ctrl.signal).then(setSurv).catch(fail)
    else if (unit === 'district') fetchDistrictMetrics(year, grp, ctrl.signal).then(setDistRows).catch(fail)
    else fetchCellMetrics(res, year, grp, ctrl.signal).then(setCellRows).catch(fail)
    return () => ctrl.abort()
  }, [metric, unit, grp, year, res])

  // Draw the current values.
  useEffect(() => {
    const m = mapRef.current
    if (!ready || !m) return
    if (metric === 'surv') {
      m.layers({ [`r${coarse}`]: [0, 24] })
      if (surv && surv.group === grp && surv.seoul_rate !== null) {
        const base = surv.seoul_rate
        m.show(`r${coarse}`, surv.cells.map((c) => [c.cell, (c.rate - base) * 100]))
      }
    } else if (unit === 'district') {
      m.layers({ dist: [0, 24] })
      m.show('dist', distRows.map((r) => [r.trdar_cd, r.net]))
    } else {
      m.layers({ [`r${coarse}`]: [0, FINE_ZOOM], [`r${fine}`]: [FINE_ZOOM, 24] })
      m.show(`r${res}`, cellRows.map((r) => [r.cell, r.net]))
    }
  }, [ready, metric, unit, grp, res, surv, distRows, cellRows, coarse, fine, mapRef])

  useEffect(() => {
    if (!playing) return
    const id = setInterval(() => setYear((y) => {
      if (y >= p.lastYear) { setPlaying(false); return y }
      return y + 1
    }), PLAY_MS)
    return () => clearInterval(id)
  }, [playing, p.lastYear])

  // Map clicks pick a cell or district.
  const lastClick = useRef(0)
  useEffect(() => {
    if (!p.click || p.click.n === lastClick.current) return
    lastClick.current = p.click.n
    setSelected({ layer: p.click.layer, key: p.click.key })
    setShowShops(false)
    setShops(null)
  }, [p.click])

  useEffect(() => {
    const m = mapRef.current
    if (!ready || !m) return
    if (!selected) return m.select(null)
    if (selected.layer === 'dist') m.select(districts.features.find((f) => f.properties.trdar_cd === selected.key)?.geometry ?? null)
    else m.select({ type: 'Polygon', coordinates: [cellToBoundary(selected.key, true)] })
  }, [ready, selected, districts, mapRef])

  const shopsAt = `${year}-12-31`
  useEffect(() => {
    if (!showShops || selected?.layer !== 'dist') { mapRef.current?.shops(null); return }
    const ctrl = new AbortController()
    fetchDistrictShops(selected.key, shopsAt, ctrl.signal)
      .then((s) => { setShops(s); mapRef.current?.shops(s) })
      .catch((e: Error) => e.name !== 'AbortError' && setError(e.message))
    return () => ctrl.abort()
  }, [showShops, selected, shopsAt, mapRef])

  // Tooltip for the hovered cell or district.
  const byKey = useMemo(() => {
    const m = new Map<string, ReactNode>()
    if (metric === 'surv') surv?.cells.forEach((c) => m.set(c.cell, <>{c.name} 일대 · {grp} {p.survivalYears}년 생존 <b>{pct(c.rate)}</b> · {num(c.opened)}곳 중</>))
    else if (unit === 'district') {
      const names = new Map(districts.features.map((f) => [f.properties.trdar_cd, f.properties.name]))
      distRows.forEach((r) => m.set(r.trdar_cd, <>{names.get(r.trdar_cd)} · {year}년 <b>{signed(r.net)}</b> · 영업 중 {num(r.open_end)}곳</>))
    } else cellRows.forEach((r) => m.set(r.cell, <>{r.name} 일대 · {year}년 <b>{signed(r.net)}</b> · 영업 중 {num(r.open_end)}곳</>))
    return m
  }, [metric, unit, surv, distRows, cellRows, districts, grp, year, p.survivalYears])
  const { onTip, hover } = p
  useEffect(() => {
    const content = hover && byKey.get(hover.key)
    onTip(hover && content ? { x: hover.x, y: hover.y, content } : null)
  }, [hover, byKey, onTip])

  const pickMetric = (v: Metric) => { setMetric(v); setPlaying(false); setSelected(null) }
  const surv0 = metric === 'surv'
  const pickCell = (cell: string, cellRes: number) => {
    if (!surv0) setUnit('grid')
    setSelected({ layer: `r${cellRes}`, key: cell })
    setShowShops(false)
    flyToCell(cell)
  }
  const pickDistrict = (d: District) => {
    setUnit('district')
    setSelected({ layer: 'dist', key: d.properties.trdar_cd })
    setShowShops(false)
    flyToDistrict(d)
  }

  return (
    <>
      <div className="glass animate-in fade-in absolute inset-x-2.5 top-2.5 flex flex-wrap items-center gap-x-2.5 gap-y-2 px-2.5 py-2 text-[13px] sm:inset-x-auto sm:top-[18px] sm:left-[18px] sm:max-w-[700px] sm:gap-3 sm:px-3 sm:py-2.5">
        {surv0 && surv
          ? <span className="text-[15px]">{surv.start}~{surv.end}년 개업</span>
          : <span className="min-w-[54px] text-[22px] font-light tabular-nums sm:min-w-16 sm:text-[26px]">{year}</span>}
        <Seg value={metric} options={[['net', '가게 증감'], ['surv', `${p.survivalYears}년 생존`]]} onChange={pickMetric} />
        {!surv0 && <Seg value={unit} options={[['grid', '동네 칸'], ['district', '상권']]} onChange={(v) => { setUnit(v); setSelected(null) }} />}
        <select aria-label="업종" value={grp} onChange={(e) => setGrp(e.target.value)}
          className="rounded-[9px] bg-black/5 px-2.5 py-1.5 text-[13px]">
          {p.groups.map((g) => <option key={g}>{g}</option>)}
        </select>
        <SearchBox districts={districts} withDistricts={!surv0} onCell={(h) => pickCell(h.cell, h.res)} onDistrict={pickDistrict} />
        <button className="text-muted-foreground ml-auto cursor-pointer text-[13px] underline underline-offset-[3px] sm:ml-0" onClick={p.onBack}>이야기로 돌아가기</button>
        <Legend low={surv0 ? '서울 평균보다 빨리 닫음' : '줄어듦'} high={surv0 ? '서울 평균보다 오래 버팀' : '늘어남'} />
        {p.source}
        {!surv0 && grp !== ALL && (
          // Checked against the official store statistics: newer shops are more often licensed only as 기타,
          // so a group's recent count can fall short of the real one (카페, 양식, 분식 went the other way in 2021-2025).
          <p className="text-muted-foreground basis-full text-[11.5px] leading-snug">
            업종별 수는 방향만 참고하세요. 업종을 기타로 신고한 가게가 늘고 있어 최근 몇 년 흐름이 실제보다 낮게 나올 수 있습니다.
          </p>
        )}
      </div>

      {!surv0 && flow && (
        <div className="glass animate-in fade-in absolute inset-x-2.5 bottom-[calc(10px+env(safe-area-inset-bottom))] grid h-[70px] grid-cols-[40px_1fr] items-center gap-2 py-1.5 pr-3 pl-2 sm:inset-x-[18px] sm:bottom-[18px] sm:h-[78px] sm:grid-cols-[44px_1fr] sm:gap-2.5 sm:pr-4 sm:pl-2.5">
          <button aria-label={playing ? '멈춤' : '재생'} className="grid size-9 cursor-pointer place-items-center rounded-full bg-[#2b2a27] text-white"
            onClick={() => { if (!playing && year >= p.lastYear) setYear(p.startYear); setPlaying(!playing) }}>
            {playing ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}
          </button>
          <div className="h-[56px] sm:h-[62px]">
            <MonthTimeline months={flow.months.filter((m) => Number(m.month.slice(0, 4)) >= p.startYear)} year={year}
              onYear={(y) => { setPlaying(false); setYear(Math.min(y, p.lastYear)) }} onTip={onTip} />
          </div>
        </div>
      )}

      {selected && selected.layer === 'dist' && (
        <div className="absolute inset-x-2.5 bottom-[calc(90px+env(safe-area-inset-bottom))] flex max-h-[60dvh] flex-col gap-3 sm:inset-x-auto sm:top-[18px] sm:right-14 sm:bottom-[110px] sm:max-h-none sm:w-80">
          <DistrictPanel trdarCd={selected.key} year={year} grp={grp} startYear={p.startYear}
            showShops={showShops} shopCount={showShops && shops ? shops.features.length : null}
            onYear={(y) => { setPlaying(false); setYear(y) }} onToggleShops={() => setShowShops((s) => !s)} onClose={() => setSelected(null)} />
          {p.shop?.jibun_key && showShops && <SpotHistory jibunKey={p.shop.jibun_key} selectedId={p.shop.id} />}
        </div>
      )}
      {selected && selected.layer !== 'dist' && (
        surv0
          ? <SurvivalDetail cell={selected.key} grp={grp} years={p.survivalYears} fewBelow={p.survivalFewBelow} onClose={() => setSelected(null)} />
          : cmp && selected.key !== cmp
            ? <CompareCard a={cmp} b={selected.key} grp={grp} className={`${detailBox} sm:w-[340px]`} onClose={() => setCmp(null)} />
            : <CellDetail cell={selected.key} grp={grp} year={year} compare={cmp === selected.key ? 'kept' : 'none'}
                onCompare={() => setCmp(cmp === selected.key ? null : selected.key)} onClose={() => setSelected(null)} />
      )}
      {cmp && !surv0 && (!selected || selected.key === cmp) && (
        <p className="glass absolute top-[calc(100%-150px)] left-1/2 -translate-x-1/2 px-3 py-1.5 text-xs whitespace-nowrap sm:top-auto sm:bottom-[110px]">
          비교할 동네 칸을 하나 더 고르세요{' '}
          <button className="text-muted-foreground cursor-pointer underline underline-offset-2" onClick={() => setCmp(null)}>취소</button>
        </p>
      )}
      {error && <p className="glass text-destructive absolute bottom-24 left-1/2 -translate-x-1/2 px-3 py-2 text-sm">불러오기 실패: {error}</p>}
    </>
  )
}

function Legend({ low, high }: { low: string; high: string }) {
  return (
    <div className="text-muted-foreground flex basis-full items-center gap-2 text-[11.5px]" aria-label={`색: 파랑은 ${low}, 주황은 ${high}`}>
      <span>{low}</span>
      <i className="h-2 w-24 rounded-full" style={{ background: `linear-gradient(90deg, ${rgb(DOWN)}, #e7e4dd, ${rgb(UP)})` }} />
      <span>{high}</span>
    </div>
  )
}

const detailBox = 'glass animate-in fade-in absolute inset-x-2.5 bottom-[calc(90px+env(safe-area-inset-bottom))] px-4 py-3.5 text-[13px] sm:inset-x-auto sm:top-[18px] sm:right-[18px] sm:bottom-auto sm:w-[270px]'

function Close({ onClick }: { onClick: () => void }) {
  return (
    <button aria-label="닫기" onClick={onClick} className="text-muted-foreground absolute top-0.5 right-1 grid size-9 cursor-pointer place-items-center">
      <X className="size-4" />
    </button>
  )
}

type CellDetailProps = { cell: string; grp: string; year: number; compare: 'none' | 'kept'; onCompare: () => void; onClose: () => void }

function CellDetail({ cell, grp, year, compare, onCompare, onClose }: CellDetailProps) {
  const [trend, setTrend] = useState<CellTrend | null>(null)
  const outlook = useOutlook(cell, grp)
  useEffect(() => {
    const ctrl = new AbortController()
    fetchCellTrend(cell, grp, ctrl.signal).then(setTrend).catch(() => {})
    return () => ctrl.abort()
  }, [cell, grp])
  if (!trend || trend.cell !== cell) return null
  const i = trend.years.findIndex((r) => r.year === year)
  const row = trend.years[i]
  const recent = trend.years.slice(Math.max(0, i - RECENT_YEARS + 1), i + 1).reduce((a, r) => a + r.net, 0)
  const color = (v: number) => (v >= 0 ? 'var(--up)' : 'var(--down)')
  return (
    <div className={detailBox}>
      <Close onClick={onClose} />
      <h2 className="text-[15px] font-semibold">{trend.name} 일대</h2>
      <p className="text-muted-foreground mb-2.5 text-xs">한 변 약 {edge(trend.res)}m 칸{grp !== '전체' && ` · ${grp}`}</p>
      <div className="flex gap-4">
        {[[num(row?.open_end ?? 0), '영업 중', undefined], [signed(row?.net ?? 0), `${year}년`, color(row?.net ?? 0)], [signed(recent), `최근 ${RECENT_YEARS}년`, color(recent)]].map(([v, l, c]) => (
          <div key={l} className="flex flex-col">
            <b className="text-[19px] font-medium tabular-nums" style={{ color: c }}>{v}</b>
            <span className="text-muted-foreground text-[11px]">{l}</span>
          </div>
        ))}
      </div>
      {row?.lots != null && row.lot_businesses != null && (
        // Lots holding shops: growth comes from new lots (spreading) or more shops per lot (stacking).
        <p className="text-muted-foreground mt-2 text-xs">
          가게 있는 번지 {num(row.lots)}곳
          {trend.years[i - RECENT_YEARS]?.lots != null && ` (${RECENT_YEARS}년 전 ${num(trend.years[i - RECENT_YEARS].lots!)}곳)`}
          {' · '}<span className="whitespace-nowrap">번지당 {(row.lot_businesses / row.lots).toFixed(1)}곳</span>
        </p>
      )}
      <SignedArea values={trend.years.map((r) => r.net)} at={i} />
      {outlook && <OutlookRows o={outlook} />}
      <button className="mt-2.5 w-full cursor-pointer rounded-lg border border-[#d6d2ca] py-1.5 text-xs" onClick={onCompare}>
        {compare === 'kept' ? '비교 취소' : '다른 동네와 비교'}
      </button>
    </div>
  )
}

function SurvivalDetail({ cell, grp, years, fewBelow, onClose }: { cell: string; grp: string; years: number; fewBelow: number; onClose: () => void }) {
  const [d, setD] = useState<CellSurvivalDetail | null>(null)
  useEffect(() => {
    const ctrl = new AbortController()
    fetchCellSurvivalDetail(cell, ctrl.signal).then(setD).catch(() => {})
    return () => ctrl.abort()
  }, [cell])
  if (!d || d.cell !== cell) return null
  return (
    <div className={`${detailBox} max-h-[60dvh] overflow-y-auto sm:max-h-none`}>
      <Close onClick={onClose} />
      <h2 className="text-[15px] font-semibold">{d.name} 일대</h2>
      <p className="text-muted-foreground mb-2.5 text-xs">{d.start}~{d.end}년에 문 연 가게 중 {years}년을 버틴 비율</p>
      {d.groups.length === 0 && <p className="text-muted-foreground text-xs">문 연 가게가 적어 계산하지 않았다.</p>}
      {d.groups.map((g) => {
        const c = g.rate >= g.seoul_rate ? 'var(--up)' : 'var(--down)'
        return (
          <div key={g.group} className={`my-1.5 grid grid-cols-[92px_1fr_40px] items-center gap-2 text-[12.5px] ${g.few ? 'text-muted-foreground' : ''} ${g.group === grp ? 'font-semibold' : ''}`}>
            <span>{g.group} <small>{num(g.opened)}곳</small></span>
            <div className="relative h-2 rounded bg-black/5">
              <i className="absolute inset-y-0 left-0 rounded" style={{ width: `${g.rate * 100}%`, background: c, opacity: g.few ? 0.4 : 0.8 }} />
              <b className="absolute -inset-y-[3px] w-0.5 bg-[#2b2a27] opacity-45" style={{ left: `${g.seoul_rate * 100}%` }} />
            </div>
            <span className="text-right tabular-nums">{pct(g.rate)}</span>
          </div>
        )
      })}
      <p className="text-muted-foreground mt-2 text-[11px] leading-normal">
        세로선은 서울 평균. 가게가 적은 칸은 서울 평균 쪽으로 당겨 계산했고, {fewBelow}곳 미만은 흐리게 표시했다.
        한 달 안에 닫은 임시 영업과 구청이 한꺼번에 정리한 폐업은 뺐다.
      </p>
    </div>
  )
}
