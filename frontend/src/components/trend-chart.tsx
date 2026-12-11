import type { DistrictMetric } from '@/lib/api'

type Row = DistrictMetric & { year: number }

type Props = {
  rows: Row[]
  startYear: number
  year: number
  onYear: (y: number) => void
}

const W = 320
const H = 170
const PAD = { l: 30, r: 30, t: 10, b: 20 }

// Openings as bars upward, closings downward; the line is shops open at year end (right axis).
export function TrendChart({ rows, startYear, year, onYear }: Props) {
  const data = rows.filter((r) => r.year >= startYear)
  if (data.length === 0) return null
  const maxBar = Math.max(1, ...data.map((r) => Math.max(r.opened, r.closed)))
  const maxLine = Math.max(1, ...data.map((r) => r.open_end))
  const innerW = W - PAD.l - PAD.r
  const innerH = H - PAD.t - PAD.b
  const mid = PAD.t + innerH / 2
  const step = innerW / data.length
  const barW = Math.max(1, step * 0.7)
  const x = (i: number) => PAD.l + i * step + (step - barW) / 2
  const yBar = (v: number) => (v / maxBar) * (innerH / 2)
  const yLine = (v: number) => PAD.t + innerH - (v / maxLine) * innerH
  const line = data.map((r, i) => `${i === 0 ? 'M' : 'L'}${x(i) + barW / 2},${yLine(r.open_end)}`).join(' ')
  const labelYears = data.filter((r) => r.year % 5 === 0)

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="연도별 개업, 폐업, 영업 중 가게 수">
      <line x1={PAD.l} x2={W - PAD.r} y1={mid} y2={mid} stroke="#dee2e6" />
      {data.map((r, i) => (
        <g key={r.year} onClick={() => onYear(r.year)} className="cursor-pointer">
          <rect x={PAD.l + i * step} y={PAD.t} width={step} height={innerH} fill={r.year === year ? '#f1f3f5' : 'transparent'} />
          <rect x={x(i)} y={mid - yBar(r.opened)} width={barW} height={yBar(r.opened)} fill="#ffa94d">
            <title>{`${r.year}년 개업 ${r.opened}`}</title>
          </rect>
          <rect x={x(i)} y={mid} width={barW} height={yBar(r.closed)} fill="#74c0fc">
            <title>{`${r.year}년 폐업 ${r.closed}`}</title>
          </rect>
        </g>
      ))}
      <path d={line} fill="none" stroke="#212529" strokeWidth={1.5} pointerEvents="none" />
      <text x={PAD.l - 4} y={PAD.t + 8} textAnchor="end" className="fill-muted-foreground text-[9px]">{maxBar}</text>
      <text x={PAD.l - 4} y={H - PAD.b} textAnchor="end" className="fill-muted-foreground text-[9px]">{maxBar}</text>
      <text x={W - PAD.r + 4} y={PAD.t + 8} className="fill-muted-foreground text-[9px]">{maxLine}</text>
      {labelYears.map((r) => (
        <text key={r.year} x={x(data.indexOf(r)) + barW / 2} y={H - 6} textAnchor="middle" className="fill-muted-foreground text-[9px]">
          {r.year}
        </text>
      ))}
    </svg>
  )
}
