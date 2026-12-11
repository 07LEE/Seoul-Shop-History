import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { Explore, type Metric, type Tip } from '@/components/explore'
import { HexMap, type HexMapHandle, type HoverInfo, type Layer } from '@/components/hex-map'
import { MethodPanel, SourceLine } from '@/components/method'
import { Story } from '@/components/story'
import { buildSlides } from '@/lib/slides'
import { clearUrl, readExplore, type ExploreState } from '@/lib/url'
import {
  fetchCellMetrics,
  fetchConfig,
  fetchDistrictGeo,
  fetchRegionGeo,
  fetchStory,
  type AppConfig,
  type DistrictCollection,
  type RegionGeo,
  type ShopProps,
  type StoryData,
} from '@/lib/api'

const PHONE = '(max-width: 640px)'
// How far the map may pan past Seoul. A phone shows Seoul above the story card, so it needs room below and above.
const PAN_PAD: [number, number] = [0.25, 0.12]
const PHONE_PAN_PAD: [number, number] = [0.25, 0.6]

function useMedia(query: string) {
  const [match, setMatch] = useState(() => matchMedia(query).matches)
  useEffect(() => {
    const mq = matchMedia(query)
    const on = () => setMatch(mq.matches)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [query])
  return match
}

type Loaded = { config: AppConfig; region: RegionGeo; districts: DistrictCollection; story: StoryData; cells: Record<number, string[]> }

export default function App() {
  const [data, setData] = useState<Loaded | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [ready, setReady] = useState(false)
  const [mode, setMode] = useState<{ name: 'story' } | ({ name: 'explore'; metric: Metric; grp: string } & Partial<ExploreState>)>({ name: 'story' })
  const [hover, setHover] = useState<HoverInfo | null>(null)
  const [click, setClick] = useState<{ layer: Layer; key: string; n: number } | null>(null)
  const [shop, setShop] = useState<ShopProps | null>(null)
  const [zoom, setZoom] = useState(0)
  const [tip, setTip] = useState<Tip>(null)
  const [method, setMethod] = useState(false)
  const closeMethod = useCallback(() => setMethod(false), [])
  const mapRef = useRef<HexMapHandle>(null)
  const mobile = useMedia(PHONE)
  // Read once: changing the pan limits would rebuild the map.
  const [panPad] = useState(() => (matchMedia(PHONE).matches ? PHONE_PAN_PAD : PAN_PAD))

  useEffect(() => {
    Promise.all([fetchConfig(), fetchRegionGeo(), fetchDistrictGeo(), fetchStory()])
      .then(async ([config, region, districts, story]) => {
        const resolutions = [story.coarse_res, story.fine_res]
        const lists = await Promise.all(resolutions.map((r) => fetchCellMetrics(r, story.year, '전체')))
        const cells = Object.fromEntries(resolutions.map((r, i) => [r, lists[i].map((c) => c.cell)]))
        setData({ config, region, districts, story, cells })
        const shared = readExplore(config.groups, config.flow_default_start_year, story.year)
        if (shared) setMode({ name: 'explore', ...shared })
      })
      .catch((e: Error) => setError(e.message))
  }, [])

  const slides = useMemo(() => (data ? buildSlides(data.story) : []), [data])
  const onReady = useCallback(() => {
    // On a phone the map credit starts folded.
    if (matchMedia(PHONE).matches) document.querySelector('.maplibregl-ctrl-attrib')?.classList.remove('maplibregl-compact-show')
    setReady(true)
  }, [])
  const onClick = useCallback((layer: Layer, key: string) => setClick((c) => ({ layer, key, n: (c?.n ?? 0) + 1 })), [])
  const onZoom = useCallback((z: number) => setZoom(z), [])

  if (error) return <p className="text-destructive p-4 text-sm">불러오기 실패: {error}</p>
  if (!data) return <p className="text-muted-foreground p-4 text-sm">불러오는 중</p>
  const { config, story } = data

  return (
    <main className="relative h-dvh overflow-hidden bg-[#faf9f6] break-keep text-[#2b2a27]">
      <HexMap
        ref={mapRef}
        styleUrl={config.map_style_url}
        region={data.region}
        districts={data.districts}
        cells={data.cells}
        maxBoundsPad={panPad}
        onReady={onReady}
        onHover={setHover}
        onClick={onClick}
        onShop={setShop}
        onZoom={onZoom}
      />
      {mode.name === 'story' ? (
        <Story slides={slides} mapRef={mapRef} ready={ready} mobile={mobile}
          footer={<SourceLine data={config.data} onMethod={() => setMethod(true)} className="mt-4" />}
          onExplore={(metric, grp) => { setTip(null); setMode({ name: 'explore', metric, grp }) }} />
      ) : (
        <Explore
          mapRef={mapRef}
          ready={ready}
          mobile={mobile}
          groups={config.groups}
          startYear={config.flow_default_start_year}
          lastYear={story.year}
          coarse={story.coarse_res}
          fine={story.fine_res}
          survivalYears={config.survival.years}
          survivalFewBelow={config.survival.few_below}
          districts={data.districts}
          init={mode}
          hover={hover}
          click={click}
          zoom={zoom}
          shop={shop}
          onTip={setTip}
          source={<SourceLine data={config.data} onMethod={() => setMethod(true)} className="basis-full" />}
          onBack={() => { setTip(null); clearUrl(); setMode({ name: 'story' }) }}
        />
      )}
      {method && <MethodPanel config={config} onClose={closeMethod} />}
      {tip && (
        <div className="pointer-events-none fixed z-10 rounded-lg bg-[#2b2a27]/90 px-2.5 py-1.5 text-xs whitespace-nowrap text-white"
          style={{ left: tip.x + 14, top: tip.y - 36 }}>{tip.content}</div>
      )}
    </main>
  )
}
