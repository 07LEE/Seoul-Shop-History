import { useEffect, useState } from 'react'

import { TrendChart } from '@/components/trend-chart'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { fetchDistrictTrend, type DistrictTrend } from '@/lib/api'
import { STAGE_COLORS } from '@/lib/metrics'

type Props = {
  trdarCd: string
  year: number
  grp: string
  startYear: number
  showShops: boolean
  shopCount: number | null
  onYear: (y: number) => void
  onToggleShops: () => void
  onClose: () => void
}

const pct = (v: number | null) => (v === null ? '-' : `${(v * 100).toFixed(1)}%`)
const yrs = (v: number | null) => (v === null ? '-' : `${v.toFixed(1)}년`)

export function DistrictPanel({ trdarCd, year, grp, startYear, showShops, shopCount, onYear, onToggleShops, onClose }: Props) {
  const [result, setResult] = useState<{ key: string; data?: DistrictTrend; error?: string } | null>(null)
  const key = `${trdarCd}|${year}|${grp}`

  useEffect(() => {
    const ctrl = new AbortController()
    fetchDistrictTrend(trdarCd, year, grp, ctrl.signal)
      .then((data) => setResult({ key, data }))
      .catch((e: Error) => e.name !== 'AbortError' && setResult({ key, error: e.message }))
    return () => ctrl.abort()
  }, [trdarCd, year, grp, key])

  // Keep showing the previous result while the year changes (for the same district).
  const data = result && result.key.startsWith(`${trdarCd}|`) ? result.data : undefined
  const row = data?.trend.find((r) => r.year === year)
  const seoul = data?.seoul.find((r) => r.year === year)

  return (
    <Card size="sm" className="max-h-full overflow-y-auto">
      <CardHeader>
        <CardTitle className="flex items-center justify-between gap-2">
          <span>{data?.district.name ?? '불러오는 중'}</span>
          <Button variant="ghost" size="sm" onClick={onClose}>닫기</Button>
        </CardTitle>
        {data && (
          <CardDescription>
            {data.district.gu} {data.district.dong} · {data.district.kind}
          </CardDescription>
        )}
      </CardHeader>
      <CardContent className="flex flex-col gap-4 text-sm">
        {result?.error && <p className="text-destructive">불러오기 실패: {result.error}</p>}
        {row && (
          <div className="grid grid-cols-2 gap-x-4 gap-y-1">
            <span className="text-muted-foreground">{year}년 말 영업 중</span>
            <span className="text-right">{row.open_end.toLocaleString('ko-KR')}곳</span>
            <span className="text-muted-foreground">개업 / 폐업</span>
            <span className="text-right">{row.opened} / {row.closed} ({row.net > 0 ? '+' : ''}{row.net})</span>
            <span className="text-muted-foreground">폐업률 (서울)</span>
            <span className="text-right">{pct(row.close_rate)} ({pct(seoul?.close_rate ?? null)})</span>
            <span className="text-muted-foreground">평균 영업 나이 (서울)</span>
            <span className="text-right">{yrs(row.avg_age_open)} ({yrs(seoul?.avg_age_open ?? null)})</span>
            <span className="text-muted-foreground">폐업 가게 영업 기간 (서울)</span>
            <span className="text-right">{yrs(row.avg_life_closed)} ({yrs(seoul?.avg_life_closed ?? null)})</span>
            <span className="text-muted-foreground">상권 단계</span>
            <span className="text-right">
              {row.stage ? <Badge style={{ backgroundColor: STAGE_COLORS[row.stage], color: '#fff' }}>{row.stage}</Badge> : '-'}
            </span>
          </div>
        )}

        {data && (
          <div>
            <p className="text-muted-foreground mb-1 text-xs">연도별 개업(위)·폐업(아래)과 영업 중 가게(선). 막대를 누르면 그해로 이동</p>
            <TrendChart rows={data.trend} startYear={startYear} year={year} onYear={onYear} />
          </div>
        )}

        {data && data.mix.groups.length > 0 && (
          <div>
            <p className="text-muted-foreground mb-1 text-xs">
              업종 구성 ({data.mix.base_year}년 → {data.mix.year}년 말 영업 중)
            </p>
            <ul className="flex flex-col gap-0.5">
              {data.mix.groups.filter((g) => g.now > 0 || g.before > 0).slice(0, 8).map((g) => {
                const diff = g.now - g.before
                return (
                  <li key={g.grp} className="flex justify-between">
                    <span>{g.grp}</span>
                    <span>
                      {g.before} → {g.now}{' '}
                      <span className={diff > 0 ? 'text-orange-600' : diff < 0 ? 'text-blue-600' : 'text-muted-foreground'}>
                        ({diff > 0 ? '+' : ''}{diff})
                      </span>
                    </span>
                  </li>
                )
              })}
            </ul>
          </div>
        )}

        <Button variant={showShops ? 'secondary' : 'outline'} size="sm" onClick={onToggleShops}>
          {showShops ? `가게 숨기기${shopCount !== null ? ` (${shopCount}곳)` : ''}` : `${year}년 말 영업 중 가게 보기`}
        </Button>
      </CardContent>
    </Card>
  )
}
