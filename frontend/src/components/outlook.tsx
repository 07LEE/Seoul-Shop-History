// One group in one place, each figure next to Seoul's: the answer to "what if I open one here".
import type { CellOutlook } from '@/lib/api'
import { pct, signed } from '@/lib/format'
import { useOutlook } from '@/lib/use-outlook'

const ALL = '전체'
const better = 'var(--up)'
const worse = 'var(--down)'

/** Change of businesses open over the recent years, as a share of what was open then. */
const change = (o: CellOutlook) => (o.open_end_before ? (o.open_end! - o.open_end_before) / o.open_end_before : null)

type Row = { label: string; note: string; value: (o: CellOutlook) => number | null; seoul: (o: CellOutlook) => number | null; fmt: (v: number) => string; higherIsBetter: boolean }

function rows(o: CellOutlook): Row[] {
  const r: Row[] = []
  if (o.open_end_before != null && o.year != null)
    r.push({ label: '가게 수 변화', note: `${o.recent_from}~${o.year}년`,
      value: change, seoul: (x) => x.seoul_recent_change, fmt: (v) => (v > 0 ? '+' : '') + pct(v), higherIsBetter: true })
  if (o.group !== ALL)
    r.push({ label: `${o.group} 비중`, note: '이 동네 가게 중', value: (x) => x.share, seoul: (x) => x.seoul_share, fmt: pct, higherIsBetter: false })
  if (o.close_years)
    r.push({ label: '폐업률', note: `${o.close_years[0]}~${o.close_years[1]}년, 해마다`, value: (x) => x.close_rate, seoul: (x) => x.seoul_close_rate, fmt: pct, higherIsBetter: false })
  if (o.survival_window)
    r.push({ label: '3년 생존', note: `${o.survival_window[0]}~${o.survival_window[1]}년 개업`, value: (x) => x.survival?.rate ?? null, seoul: (x) => x.survival?.seoul_rate ?? null, fmt: pct, higherIsBetter: true })
  return r
}

function tone(row: Row, v: number | null, s: number | null) {
  if (v == null || s == null || row.label.endsWith('비중')) return undefined
  return (v >= s) === row.higherIsBetter ? better : worse
}

/** The outlook lines under a cell's detail. */
export function OutlookRows({ o }: { o: CellOutlook }) {
  if (o.year == null) return null
  return (
    <div className="mt-3 border-t border-black/5 pt-2.5">
      <p className="text-muted-foreground mb-1.5 text-[11px]">서울과 비교{o.group !== ALL && ` · ${o.group}`}</p>
      {rows(o).map((row) => {
        const v = row.value(o), s = row.seoul(o)
        return (
          <div key={row.label} className="my-1 grid grid-cols-[1fr_auto_auto] items-baseline gap-x-3 text-[12.5px]">
            <span>{row.label} <small className="text-muted-foreground">{row.note}</small></span>
            <b className="font-medium tabular-nums" style={{ color: tone(row, v, s) }}>{v == null ? '—' : row.fmt(v)}</b>
            <span className="text-muted-foreground w-[62px] text-right tabular-nums">서울 {s == null ? '—' : row.fmt(s)}</span>
          </div>
        )
      })}
      {o.survival == null && o.survival_window && <p className="text-muted-foreground text-[11px]">문 연 가게가 적어 생존율은 계산하지 않았다.</p>}
    </div>
  )
}

/** Two places side by side, with Seoul as the third column. */
export function CompareCard({ a, b, grp, className, onClose }: { a: string; b: string; grp: string; className: string; onClose: () => void }) {
  const oa = useOutlook(a, grp), ob = useOutlook(b, grp)
  if (!oa || !ob) return null
  const list = rows(oa.year != null ? oa : ob)
  return (
    <div className={className}>
      <div className="mb-2 flex items-start justify-between gap-2">
        <h2 className="text-[15px] font-semibold">두 동네 비교{grp !== ALL && ` · ${grp}`}</h2>
        <button className="text-muted-foreground cursor-pointer text-xs underline underline-offset-2" onClick={onClose}>비교 끝내기</button>
      </div>
      <div className="grid grid-cols-[1fr_auto_auto_auto] items-baseline gap-x-3 gap-y-1.5 text-[12.5px]">
        <span />
        {[oa, ob].map((o) => <b key={o.cell} className="max-w-[80px] text-right font-semibold leading-tight">{o.name.split(' ').pop()}</b>)}
        <span className="text-muted-foreground text-right">서울</span>
        <span className="text-muted-foreground">영업 중 <small>{oa.year}년</small></span>
        {[oa, ob].map((o) => <span key={o.cell} className="text-right tabular-nums">{o.open_end ?? '—'}</span>)}
        <span />
        <span className="text-muted-foreground">늘고 준 가게 <small>{oa.recent_from}~{oa.year}년</small></span>
        {[oa, ob].map((o) => <span key={o.cell} className="text-right tabular-nums">{o.year == null ? '—' : signed(o.recent_net)}</span>)}
        <span />
        {list.map((row) => (
          <Line key={row.label} row={row} os={[oa, ob]} />
        ))}
      </div>
    </div>
  )
}

function Line({ row, os }: { row: Row; os: CellOutlook[] }) {
  const s = row.seoul(os[0]) ?? row.seoul(os[1])
  return (
    <>
      <span>{row.label} <small className="text-muted-foreground block">{row.note}</small></span>
      {os.map((o) => {
        const v = o.year == null ? null : row.value(o)
        return <b key={o.cell} className="text-right font-medium tabular-nums" style={{ color: tone(row, v, s) }}>{v == null ? '—' : row.fmt(v)}</b>
      })}
      <span className="text-muted-foreground text-right tabular-nums">{s == null ? '—' : row.fmt(s)}</span>
    </>
  )
}
