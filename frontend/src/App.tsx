import { useEffect, useMemo, useState } from 'react'

import { ShopMap } from '@/components/shop-map'
import { SpotHistory } from '@/components/spot-history'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Slider } from '@/components/ui/slider'
import { fetchConfig, fetchPeriod, fetchShops, type Period, type ShopCollection, type ShopProps } from '@/lib/api'

const EMPTY: ShopCollection = { type: 'FeatureCollection', features: [] }

// Turn the period into monthly steps. Step 0 is the first day of the start month.
function monthIndex(iso: string) {
  const [y, m] = iso.split('-').map(Number)
  return y * 12 + (m - 1)
}

function monthToDate(index: number) {
  const y = Math.floor(index / 12)
  const m = (index % 12) + 1
  return `${y}-${String(m).padStart(2, '0')}-01`
}

export default function App() {
  const [styleUrl, setStyleUrl] = useState<string | null>(null)
  const [period, setPeriod] = useState<Period | null>(null)
  const [month, setMonth] = useState<number | null>(null)
  const [shops, setShops] = useState<ShopCollection>(EMPTY)
  const [selected, setSelected] = useState<ShopProps | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    Promise.all([fetchConfig(), fetchPeriod()])
      .then(([config, p]) => {
        setStyleUrl(config.map_style_url)
        setPeriod(p)
        if (p.end) setMonth(monthIndex(p.end))
      })
      .catch((e: Error) => setError(e.message))
  }, [])

  const range = useMemo(
    () => (period?.start && period.end ? { min: monthIndex(period.start), max: monthIndex(period.end) } : null),
    [period],
  )
  const at = month === null ? null : monthToDate(month)

  useEffect(() => {
    if (!at) return
    const ctrl = new AbortController()
    fetchShops(at, ctrl.signal)
      .then(setShops)
      .catch((e: Error) => e.name !== 'AbortError' && setError(e.message))
    return () => ctrl.abort()
  }, [at])

  return (
    <main className="flex h-svh">
      <aside className="flex w-80 shrink-0 flex-col gap-4 overflow-y-auto border-r p-4">
        <div>
          <h1 className="text-xl font-semibold">골목 흥망사</h1>
          <p className="text-muted-foreground text-sm">인허가 데이터로 보는 서울 가게의 개업과 폐업</p>
        </div>

        {error && <p className="text-destructive text-sm">불러오기 실패: {error}</p>}

        {period && period.total === 0 && (
          <p className="text-muted-foreground text-sm">
            아직 데이터가 없습니다. <code>python -m app.collect</code>로 수집하세요.
          </p>
        )}

        {range && month !== null && at && (
          <Card size="sm">
            <CardHeader>
              <CardTitle>{at.slice(0, 7).replace('-', '년 ')}월</CardTitle>
              <CardDescription>이 시점에 영업 중인 가게 {shops.features.length}곳</CardDescription>
            </CardHeader>
            <CardContent>
              <Slider
                min={range.min}
                max={range.max}
                step={1}
                value={[month]}
                onValueChange={([v]) => setMonth(v)}
              />
              <div className="text-muted-foreground mt-2 flex justify-between text-xs">
                <span>{period?.start?.slice(0, 4)}</span>
                <span>{period?.end?.slice(0, 4)}</span>
              </div>
            </CardContent>
          </Card>
        )}

        {selected && (
          <Card size="sm">
            <CardHeader>
              <CardTitle>{selected.name ?? '이름 없음'}</CardTitle>
              <CardDescription>{selected.address}</CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-2 text-sm">
              <div className="flex gap-2">
                {selected.uptae && <Badge variant="secondary">{selected.uptae}</Badge>}
                {selected.status && <Badge variant="outline">{selected.status}</Badge>}
              </div>
              <p>인허가 {selected.opened_on ?? '-'}</p>
              <p>폐업 {selected.closed_on ?? '-'}</p>
            </CardContent>
          </Card>
        )}

        {selected?.jibun_key && <SpotHistory jibunKey={selected.jibun_key} selectedId={selected.id} />}

        {period && period.total > 0 && (
          <p className="text-muted-foreground mt-auto text-xs">수집된 가게 {period.total}곳</p>
        )}
      </aside>

      <section className="relative flex-1">
        {styleUrl && <ShopMap styleUrl={styleUrl} shops={shops} onSelect={setSelected} />}
      </section>
    </main>
  )
}
