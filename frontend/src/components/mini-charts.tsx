import { useEffect, useId, useRef, useState } from 'react'

import { DOWN, UP, rgb } from '@/lib/format'
import { smoothPath } from '@/lib/paths'

const MUTED = '#8a8780'
const INK = '#2b2a27'

/** Bars around zero. Marked years are drawn darker and labeled, with the first and last year. */
export function BarChart({ series, marks = [] }: { series: [number, number][]; marks?: number[] }) {
  const W = 340, H = 90, top = 6, base = 72, mid = (base + top) / 2
  const max = Math.max(...series.map(([, v]) => Math.abs(v)))
  const k = (base - top) / 2 / max, bw = W / series.length
  const labeled = [0, series.length - 1, ...marks.map((y) => series.findIndex(([x]) => x === y)).filter((i) => i > 2 && i < series.length - 3)]
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="mt-3 block h-16 w-full overflow-visible sm:mt-4 sm:h-[90px]">
      <line x1={0} x2={W} y1={mid} y2={mid} stroke={INK} opacity={0.15} />
      {series.map(([y, v], i) => (
        <rect key={y} x={i * bw + 1} width={bw - 2} y={v >= 0 ? mid - v * k : mid} height={Math.abs(v) * k} rx={1.5}
          fill={rgb(v >= 0 ? UP : DOWN, marks.includes(y) ? 0.95 : 0.4)} />
      ))}
      {labeled.map((i) => (
        <text key={i} x={i * bw + bw / 2} y={H - 2} fontSize={11} textAnchor="middle" fill={MUTED}>{series[i][0]}</text>
      ))}
    </svg>
  )
}

/** Line with the first and last value labeled. */
export function LineChart({ series, color, format }: { series: [number, number][]; color: string; format: (v: number) => string }) {
  const W = 340, H = 90
  const vs = series.map(([, v]) => v)
  const lo = Math.min(...vs), hi = Math.max(...vs), dx = W / (series.length - 1)
  const pts = vs.map((v, i) => [i * dx, 66 - ((v - lo) / (hi - lo || 1)) * 56] as [number, number])
  const line = smoothPath(pts), first = pts[0], last = pts[pts.length - 1]
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="mt-3 block h-16 w-full overflow-visible sm:mt-4 sm:h-[90px]">
      <path d={`${line} L${W},74 L0,74 Z`} fill={color} opacity={0.12} />
      <path d={line} fill="none" stroke={color} strokeWidth={2} />
      <circle cx={last[0]} cy={last[1]} r={3.5} fill={color} />
      <text x={last[0]} y={last[1] - 9} fontSize={12} textAnchor="end" fill={color}>{format(vs[vs.length - 1])}</text>
      <text x={first[0]} y={first[1] - 9} fontSize={12} fill={MUTED}>{format(vs[0])}</text>
      <text x={0} y={H - 2} fontSize={11} fill={MUTED}>{series[0][0]}</text>
      <text x={W} y={H - 2} fontSize={11} textAnchor="end" fill={MUTED}>{series[series.length - 1][0]}</text>
    </svg>
  )
}

/** Area above zero in one color and below zero in the other, with a dot at `at`. */
export function SignedArea({ values, at, height = 48 }: { values: number[]; at: number; height?: number }) {
  const W = 270, H = height, mid = H / 2
  const max = Math.max(1, ...values.map(Math.abs)), dx = W / Math.max(1, values.length - 1)
  const pts = values.map((v, i) => [i * dx, mid - (v / max) * (mid - 3)] as [number, number])
  const line = smoothPath(pts), area = `${line} L${W},${mid} L0,${mid} Z`
  const id = useId().replace(/:/g, '')
  return (
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="mt-2 block w-full" style={{ height: H }}>
      <defs>
        <clipPath id={`${id}u`}><rect width={W} height={mid} /></clipPath>
        <clipPath id={`${id}d`}><rect y={mid} width={W} height={mid} /></clipPath>
      </defs>
      <path d={area} fill={rgb(UP, 0.35)} clipPath={`url(#${id}u)`} />
      <path d={area} fill={rgb(DOWN, 0.35)} clipPath={`url(#${id}d)`} />
      <path d={line} fill="none" stroke={INK} strokeWidth={1} opacity={0.5} />
      {pts[at] && <circle cx={pts[at][0]} cy={pts[at][1]} r={3} fill={INK} />}
    </svg>
  )
}

type Month = { month: string; opened: number; closed: number; bulk_closed: number }

/** Monthly openings minus closings (bulk closings left out), with the selected year shaded. Click picks a year. */
export function MonthTimeline({ months, year, onYear, onTip }: {
  months: Month[]
  year: number
  onYear: (y: number) => void
  onTip: (tip: { x: number; y: number; content: string } | null) => void
}) {
  const ref = useRef<SVGSVGElement>(null)
  const [size, setSize] = useState({ w: 0, h: 0 })
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const obs = new ResizeObserver(() => setSize({ w: el.clientWidth, h: el.clientHeight }))
    obs.observe(el)
    return () => obs.disconnect()
  }, [])
  const { w: W, h: H } = size
  const ok = W > 0 && H > 0 && months.length > 1
  const dx = ok ? W / (months.length - 1) : 0
  const raw = months.map((m) => m.opened - (m.closed - m.bulk_closed))
  // Three-month average: single months are noisy.
  const avg = raw.map((_, i) => { const s = raw.slice(Math.max(0, i - 1), i + 2); return s.reduce((a, b) => a + b, 0) / s.length })
  const axisH = H - 13, mid = axisH * 0.55, k = (mid - 3) / Math.max(1, ...avg.map(Math.abs))
  const line = ok ? smoothPath(avg.map((v, i) => [i * dx, mid - v * k])) : ''
  const sel = months.findIndex((m) => m.month === `${year}-01`)
  const at = (x: number) => months[Math.max(0, Math.min(months.length - 1, Math.round(x / dx)))]
  return (
    <svg
      ref={ref}
      viewBox={ok ? `0 0 ${W} ${H}` : undefined}
      className="block h-full w-full cursor-pointer overflow-visible"
      onClick={(e) => ok && onYear(Number(at(e.nativeEvent.offsetX).month.slice(0, 4)))}
      onMouseMove={(e) => {
        if (!ok) return
        const m = at(e.nativeEvent.offsetX)
        onTip({ x: e.clientX, y: e.clientY, content: `${m.month} · 개업 ${m.opened.toLocaleString('ko-KR')} · 폐업 ${m.closed.toLocaleString('ko-KR')}${m.bulk_closed ? ` (구청 일괄 ${m.bulk_closed.toLocaleString('ko-KR')})` : ''}` })
      }}
      onMouseLeave={() => onTip(null)}
    >
      {ok && (
        <>
          <defs>
            <clipPath id="tlu"><rect width={W} height={mid} /></clipPath>
            <clipPath id="tld"><rect y={mid} width={W} height={axisH} /></clipPath>
          </defs>
          {sel >= 0 && <rect x={sel * dx} width={dx * 12} height={axisH} rx={4} fill={INK} opacity={0.08} />}
          <path d={`${line} L${W},${mid} L0,${mid} Z`} fill={rgb(UP, 0.4)} clipPath="url(#tlu)" />
          <path d={`${line} L${W},${mid} L0,${mid} Z`} fill={rgb(DOWN, 0.4)} clipPath="url(#tld)" />
          <path d={line} fill="none" stroke={INK} strokeWidth={1} opacity={0.45} />
          {months.map((m, i) => m.month.endsWith('-01') && Number(m.month.slice(0, 4)) % 5 === 0 && (
            <text key={m.month} x={i * dx} y={H - 1} fontSize={10} fill={MUTED}>{m.month.slice(0, 4)}</text>
          ))}
        </>
      )}
    </svg>
  )
}
