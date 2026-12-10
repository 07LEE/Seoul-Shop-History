import type { DistrictMetric } from '@/lib/api'

export type MetricKey = 'net' | 'close_rate' | 'open_rate' | 'open_end' | 'avg_age_open' | 'stage'

type NumericMetric = {
  key: Exclude<MetricKey, 'stage'>
  label: string
  kind: 'diverging' | 'sequential'
  // Districts with small counts have very noisy rates, so leave them uncolored.
  minBase?: number
  format: (v: number) => string
  description: string
}

type CategoryMetric = { key: 'stage'; label: string; kind: 'category'; description: string }

export type Metric = NumericMetric | CategoryMetric

const pct = (v: number) => `${(v * 100).toFixed(1)}%`
const count = (v: number) => v.toLocaleString('ko-KR')
const signed = (v: number) => (v > 0 ? `+${count(v)}` : count(v))
const years = (v: number) => `${v.toFixed(1)}년`

export const METRICS: Metric[] = [
  { key: 'net', label: '순증감', kind: 'diverging', format: signed, description: '그해 개업 − 폐업' },
  { key: 'close_rate', label: '폐업률', kind: 'sequential', minBase: 10, format: pct, description: '기초 영업 수 대비 그해 폐업' },
  { key: 'open_rate', label: '개업률', kind: 'sequential', minBase: 10, format: pct, description: '기초 영업 수 대비 그해 개업' },
  { key: 'open_end', label: '영업 중 가게', kind: 'sequential', format: count, description: '그해 말 영업 중인 가게 수' },
  { key: 'avg_age_open', label: '평균 영업 나이', kind: 'sequential', minBase: 10, format: years, description: '그해 말 영업 중인 가게가 문을 연 지 평균 몇 년' },
  { key: 'stage', label: '상권 단계', kind: 'category', description: '영업 나이와 폐업 가게 영업 기간을 서울 평균과 비교' },
]

export const STAGE_COLORS: Record<string, string> = {
  다이나믹: '#e8590c',
  상권확장: '#2f9e44',
  상권축소: '#1c7ed6',
  정체: '#868e96',
}

export const DIVERGING = ['#1864ab', '#74c0fc', '#f1f3f5', '#ffa94d', '#d9480f']
export const SEQUENTIAL = ['#fff4e6', '#ffd8a8', '#ffa94d', '#f76707', '#c2255c']

export function metricValue(m: NumericMetric, row: DistrictMetric): number | null {
  if (m.minBase !== undefined && row.open_start < m.minBase) return null
  const v = row[m.key]
  return v === null || v === undefined ? null : v
}

function quantile(sorted: number[], q: number) {
  if (sorted.length === 0) return 0
  const i = Math.min(sorted.length - 1, Math.max(0, Math.round(q * (sorted.length - 1))))
  return sorted[i]
}

// Color stop boundaries. Cut at quantiles so a few extremes don't take up the whole scale.
export function colorStops(m: NumericMetric, values: number[]): number[] {
  const sorted = values.filter((v) => Number.isFinite(v)).sort((a, b) => a - b)
  if (m.kind === 'diverging') {
    const abs = sorted.map(Math.abs).sort((a, b) => a - b)
    const max = Math.max(1, quantile(abs, 0.95))
    return [-max, -max / 3, 0, max / 3, max]
  }
  const lo = quantile(sorted, 0.05)
  const hi = Math.max(lo + 1e-9, quantile(sorted, 0.95))
  return [0, 0.25, 0.5, 0.75, 1].map((t) => lo + (hi - lo) * t)
}
