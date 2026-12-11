import { useEffect, useState } from 'react'

import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { fetchSpotHistory, type SpotShop } from '@/lib/api'

type Props = { jibunKey: string; selectedId: string }

// Show shops that were at the same lot in license date order.
export function SpotHistory({ jibunKey, selectedId }: Props) {
  // Store the result with the lot it was requested for, so picking another lot never shows a stale result.
  const [result, setResult] = useState<{ key: string; shops?: SpotShop[]; error?: string } | null>(null)

  useEffect(() => {
    const ctrl = new AbortController()
    fetchSpotHistory(jibunKey, ctrl.signal)
      .then((shops) => setResult({ key: jibunKey, shops }))
      .catch((e: Error) => e.name !== 'AbortError' && setResult({ key: jibunKey, error: e.message }))
    return () => ctrl.abort()
  }, [jibunKey])

  const current = result?.key === jibunKey ? result : null
  const shops = current?.shops ?? null
  const error = current?.error ?? null

  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>이 자리의 가게 이력</CardTitle>
        <CardDescription>{jibunKey}</CardDescription>
      </CardHeader>
      <CardContent>
        {error && <p className="text-destructive text-sm">불러오기 실패: {error}</p>}
        {!shops && !error && <p className="text-muted-foreground text-sm">불러오는 중</p>}
        {shops && (
          <ol className="flex flex-col gap-3 border-l pl-3">
            {shops.map((s) => (
              <li key={s.id} className={s.id === selectedId ? 'font-medium' : 'text-muted-foreground'}>
                <div className="flex items-center gap-2 text-sm">
                  <span>{s.name ?? '이름 없음'}</span>
                  {s.uptae && <Badge variant="secondary">{s.uptae}</Badge>}
                </div>
                <p className="text-xs">
                  {s.opened_on ?? '?'} ~ {s.closed_on ?? '영업 중'}
                  {s.years !== null && ` (${s.years}년)`}
                </p>
              </li>
            ))}
          </ol>
        )}
        {shops && shops.length === 1 && (
          <p className="text-muted-foreground mt-3 text-xs">이 번지에는 아직 다른 가게 기록이 없습니다.</p>
        )}
      </CardContent>
    </Card>
  )
}
