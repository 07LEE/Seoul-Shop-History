import type { ReactNode } from 'react'
import { getHexagonEdgeLengthAvg, UNITS } from 'h3-js'

import { BarChart, LineChart } from '@/components/mini-charts'
import type { LngLat, Pair, StoryData } from '@/lib/api'
import { DOWN, UP, dong, josa, num, pct, pct1, rgb, signed } from '@/lib/format'

export type MapView = {
  layer: `r${number}`
  pairs?: Pair[]
  frames?: { years: number[]; pairs: (y: number) => Pair[] }
  center?: LngLat
  points?: { name: string; center: LngLat }[]
}

export type Slide = {
  title: string
  big: string
  unit: string
  text: string
  chart?: ReactNode
  action?: { label: string; metric: 'net' | 'surv'; grp: string }
  map: MapView
}

/** Edge of a cell in meters, rounded to tens, for "한 변 약 …m 칸". */
export const edge = (res: number) => Math.round(getHexagonEdgeLengthAvg(res, UNITS.m) / 10) * 10

export function buildSlides(d: StoryData): Slide[] {
  const { year, coarse_res: coarse, fine_res: fine } = d
  const net = new Map(d.decline.series)
  const s = d.spotlight, g = d.growth, sp = d.space, sv = d.survival, p = d.place, nx = d.next

  // 1. Decline. Mention the covid years only when Seoul still grew in them.
  const [covidFrom, covidTo] = d.decline.covid
  const covid = Array.from({ length: covidTo - covidFrom + 1 }, (_, i) => covidFrom + i).every((y) => (net.get(y) ?? 0) > 0)
  const decline: Slide = {
    title: '서울 음식점이 줄기 시작했다',
    big: signed(d.decline.net),
    unit: `${year}년 개업 − 폐업 (곳)`,
    text: `${d.decline.grow_from}년부터 ${d.decline.first_down - d.decline.grow_from}년 동안 해마다 늘던 서울 음식점이 ${d.decline.first_down}년부터 문 닫는 곳이 더 많아졌다.` +
      (covid ? ` 코로나가 한창이던 ${covidFrom}~${String(covidTo).slice(2)}년에도 늘었고, 줄기 시작한 건 그 ${d.decline.first_down - covidTo}년 뒤다.` : ''),
    chart: <BarChart series={d.decline.series} marks={[covidFrom, d.decline.first_down]} />,
    map: { layer: `r${coarse}`, pairs: d.decline.cells },
  }

  // 2. A neighborhood that spread and cooled.
  const years = Object.keys(s.frames).map(Number).sort((a, b) => a - b)
  const lastNet = (s.frames[String(s.end)] ?? []).reduce((a, [, v]) => a + v, 0)
  const spotlight: Slide = {
    title: lastNet < 0 ? '뜬 동네도 식는다' : '뜬 동네는 옆으로 번진다',
    big: `${s.name} 일대`,
    unit: `한 변 약 ${edge(fine)}m 칸, ${s.start}~${s.end}년 해마다 순증감`,
    text: `최근 ${s.recent_years}년 동안 이 일대에서 가게가 ${signed(s.recent_net)}곳 늘었다. 지도가 해마다 바뀌는 모습을 보면 주변으로 번졌고, ${s.end}년에는 ${lastNet < 0 ? `${num(-lastNet)}곳 줄었다` : `${num(lastNet)}곳 늘었다`}.`,
    map: { layer: `r${fine}`, center: s.center, frames: { years, pairs: (y) => s.frames[String(y)] ?? [] } },
  }

  // 3. One group's growth.
  const ratio = (g.count_end / g.count_start).toFixed(1)
  const growth: Slide = {
    title: `${josa(g.group, '이', '가')} ${ratio}배가 됐다`,
    big: `${ratio}배`,
    unit: `${g.start}년 ${num(g.count_start)}곳 → ${year}년 ${num(g.count_end)}곳`,
    text: `지도는 ${g.start}년 이후 ${josa(g.group, '이', '가')} 가장 많이 늘어난 동네 ${g.cells.length}곳이다. 가장 많이 는 곳은 ${g.top.map(([n, v]) => `${dong(n)}(${signed(v)})`).join(', ')}.`,
    chart: <LineChart series={g.series} color={rgb(UP)} format={num} />,
    map: { layer: `r${coarse}`, pairs: g.cells },
  }

  // 3b. Where the new businesses found room: new lots (alleys, new buildings) or more per lot (stacking).
  const perLot = (b: number, l: number) => (b / l).toFixed(2)
  const space: Slide = {
    title: '자리는 그대로인데 어떻게 늘었나',
    big: `${perLot(sp.biz_end, sp.lots_end)}곳`,
    unit: `${sp.end}년 가게 있는 번지 하나에 든 가게 (${sp.start}년 ${perLot(sp.biz_start, sp.lots_start)}곳)`,
    text: `${sp.start}년 이후 가게 있는 번지는 ${num(sp.lots_start)}곳에서 ${num(sp.lots_end)}곳으로, 가게는 ${num(sp.biz_start)}곳에서 ${num(sp.biz_end)}곳으로 늘었다. ` +
      `늘어난 가게의 약 ${pct(sp.share)}는 가게가 없던 번지에, 나머지는 이미 가게가 있던 건물에 들어섰다.` +
      (sp.spread && sp.stack ? ` 새 골목으로 가장 많이 번진 곳은 ${dong(sp.spread.name)}, 건물 안으로 가장 많이 쌓인 곳은 ${dong(sp.stack.name)}.` : '') +
      ` 주황은 새 번지로, 파랑은 있던 건물로 더 많이 늘어난 동네다.`,
    chart: <LineChart series={sp.series} color={rgb(UP)} format={(v) => v.toFixed(2)} />,
    map: { layer: `r${coarse}`, pairs: sp.cells },
  }

  // 4. Newer businesses close sooner.
  const survival: Slide = {
    title: sv.latest[1] < sv.best[1] ? '새 가게는 더 빨리 닫는다' : '새 가게도 오래 버틴다',
    big: pct(sv.latest[1]),
    unit: `${sv.latest[0]}년에 문 연 가게 중 ${sv.years}년을 버틴 비율`,
    text: `${sv.best[0]}년에 문 연 가게는 ${pct(sv.best[1])}가 ${sv.years}년을 버텼다. 지도는 ${year}년 폐업률이 서울 평균(${pct1(sv.close_rate)})의 ${sv.close_ratio}배를 넘은 동네다.`,
    chart: <LineChart series={sv.series} color={rgb(DOWN)} format={pct} />,
    map: { layer: `r${coarse}`, pairs: sv.cells.map(([k, v]) => [k, -v]) },
  }

  // 5. The same group lasts longer in some places.
  const place: Slide = {
    title: `같은 ${p.group}도 어디서 여느냐에 따라 다르다`,
    big: `${pct(p.low.rate)} ~ ${pct(p.high.rate)}`,
    unit: `${josa(p.group, '이', '가')} ${p.min_opened}곳 넘게 문 연 동네 ${p.count}곳의 ${sv.years}년 생존율`,
    text: `${p.start}~${p.end}년에 문 연 ${p.group} 기준이다. 가장 낮은 곳은 ${dong(p.low.name)}(${pct(p.low.rate)}), 가장 높은 곳은 ${dong(p.high.name)}(${pct(p.high.rate)}). ` +
      `열 곳 중 여덟 곳은 ${pct(p.p10)}~${pct(p.p90)} 사이다. 주황은 서울 평균(${pct(p.seoul_rate)})보다 오래 버틴 동네, 파랑은 빨리 닫은 동네다.`,
    action: { label: '업종별로 둘러보기', metric: 'surv', grp: p.group },
    map: { layer: `r${coarse}`, pairs: p.cells.map(([k, v]) => [k, v * 100]) },
  }

  // 6. Cells that kept growing. Say so when Seoul shrank in the same years.
  const down = d.decline.series.filter(([y, v]) => y >= nx.start && y <= nx.end && v < 0).map(([y]) => y)
  const next: Slide = {
    title: '다음에 뜰 곳',
    big: `${nx.cells.length}곳`,
    unit: `${nx.start}~${nx.end}년 해마다 가게가 늘어난 ${edge(fine)}m 칸`,
    text: (down.length ? `서울 전체가 줄어든 ${down.length > 1 ? `${down[0]}~${down[down.length - 1]}` : down[0]}년에도 늘었다. ` : '') +
      `${nx.cells.map((c) => dong(c.name)).join(', ')}.`,
    action: { label: '직접 둘러보기', metric: 'net', grp: '전체' },
    map: { layer: `r${fine}`, pairs: nx.cells.map((c) => [c.cell, c.net]), points: nx.cells.map((c) => ({ name: dong(c.name), center: c.center })) },
  }

  return [decline, spotlight, growth, space, survival, place, next]
}
