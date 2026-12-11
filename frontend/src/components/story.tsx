import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import type { PaddingOptions } from 'maplibre-gl'

import type { HexMapHandle } from '@/components/hex-map'
import type { Slide } from '@/lib/slides'

const FRAME_MS = 1200
const SPOTLIGHT_ZOOM = 12.7
// On a phone the map is narrow: zoom in on Seoul a little, and out on the spotlight.
const MOBILE_ZOOM_IN = 0.45
const MOBILE_SPOTLIGHT_ZOOM_OUT = 0.6

type Props = {
  slides: Slide[]
  mapRef: RefObject<HexMapHandle | null>
  ready: boolean
  mobile: boolean
  onExplore: (metric: 'net' | 'surv', grp: string) => void
  /** Under every slide: where the data comes from. */
  footer: ReactNode
}

export function Story({ slides, mapRef, ready, mobile, onExplore, footer }: Props) {
  const [i, setI] = useState(0)
  const [frameYear, setFrameYear] = useState<number | null>(null)
  const card = useRef<HTMLDivElement>(null)
  const swipe = useRef<{ x: number; y: number } | null>(null)
  const go = (n: number) => n >= 0 && n < slides.length && setI(n)
  const slide = slides[i]

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'ArrowRight') setI((n) => Math.min(slides.length - 1, n + 1))
      if (e.key === 'ArrowLeft') setI((n) => Math.max(0, n - 1))
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [slides.length])

  // Move and color the map for the slide; the card is rendered by now, so its height is known.
  useEffect(() => {
    const m = mapRef.current
    if (!ready || !m) return
    const v = slide.map
    const pad: PaddingOptions = mobile
      ? { top: 50, bottom: (card.current?.offsetHeight ?? 0) + 84, left: 16, right: 16 }
      : { top: 40, bottom: 90, left: 470, right: 40 }
    m.layers({ [v.layer]: [0, 24] })
    m.points(v.points ?? [])
    m.select(null)
    m.shops(null)
    if (v.center) m.flyTo(v.center, SPOTLIGHT_ZOOM - (mobile ? MOBILE_SPOTLIGHT_ZOOM_OUT : 0), pad, 1400)
    else m.fitSeoul(pad, mobile ? MOBILE_ZOOM_IN : 0, 1100)
    if (card.current) card.current.scrollTop = 0
    if (!v.frames) {
      m.show(v.layer, v.pairs ?? [])
      return
    }
    const { years, pairs } = v.frames
    let k = 0
    const tick = () => {
      const y = years[k]
      setFrameYear(y)
      m.show(v.layer, pairs(y))
      k = (k + 1) % years.length
    }
    tick()
    const id = setInterval(tick, FRAME_MS)
    return () => clearInterval(id)
  }, [ready, slide, mobile, mapRef])

  return (
    <>
      <div
        ref={card}
        className="glass absolute inset-x-2.5 bottom-[calc(70px+env(safe-area-inset-bottom))] max-h-[58dvh] overflow-y-auto px-5 pt-[18px] pb-4 sm:inset-x-auto sm:top-1/2 sm:bottom-auto sm:left-10 sm:max-h-none sm:w-[400px] sm:-translate-y-1/2 sm:px-[30px] sm:pt-7 sm:pb-6"
        onTouchStart={(e) => (swipe.current = { x: e.touches[0].clientX, y: e.touches[0].clientY })}
        onTouchEnd={(e) => {
          const s = swipe.current
          swipe.current = null
          if (!s) return
          const dx = e.changedTouches[0].clientX - s.x, dy = e.changedTouches[0].clientY - s.y
          if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) go(i + (dx < 0 ? 1 : -1))
        }}
      >
        <div key={i} className="animate-in fade-in duration-300">
          <div className="text-muted-foreground text-xs tracking-wider">{i + 1} / {slides.length}</div>
          <h1 className="mt-1 mb-2.5 text-xl leading-snug font-semibold sm:mt-2 sm:mb-3.5 sm:text-[26px]">{slide.title}</h1>
          <div className="text-[40px] leading-none font-light tracking-tight tabular-nums sm:text-[58px]">{slide.big}</div>
          <div className="text-muted-foreground mt-1 text-[13px] sm:mt-1.5 sm:text-[15px]">{slide.unit}</div>
          <p className="mt-2.5 text-[13.5px] leading-relaxed text-[#55524c] sm:mt-4 sm:text-[14.5px]">{slide.text}</p>
          {slide.chart}
          {slide.action && (
            <button
              className={`mt-4 w-full cursor-pointer rounded-[10px] px-4 py-3 text-[15px] sm:w-auto sm:py-2.5 sm:text-sm ${i === slides.length - 1 ? 'bg-[#2b2a27] text-white' : 'border border-[#d6d2ca]'}`}
              onClick={() => onExplore(slide.action!.metric, slide.action!.grp)}
            >
              {slide.action.label} →
            </button>
          )}
        </div>
        {footer}
      </div>

      {slide.map.frames && frameYear !== null && (
        <div className="glass absolute top-3 right-3 px-3 py-1.5 text-lg font-light tabular-nums sm:top-6 sm:right-7 sm:px-3.5 sm:py-2 sm:text-[22px]">{frameYear}</div>
      )}

      <nav className="glass absolute bottom-[calc(12px+env(safe-area-inset-bottom))] left-1/2 flex -translate-x-1/2 items-center gap-3 px-2 py-1 sm:bottom-7 sm:px-2.5 sm:py-2">
        <button aria-label="이전" disabled={i === 0} onClick={() => go(i - 1)} className="size-11 cursor-pointer rounded-full hover:bg-black/5 disabled:cursor-default disabled:opacity-25 sm:size-9">←</button>
        <div className="flex gap-[7px]">
          {slides.map((_, k) => (
            <button key={k} aria-label={`${k + 1}번째`} onClick={() => go(k)}
              className={`h-[7px] cursor-pointer rounded-full transition-all ${k === i ? 'w-5 bg-[#2b2a27]' : 'w-[7px] bg-[#cfccc5]'}`} />
          ))}
        </div>
        <button aria-label="다음" disabled={i === slides.length - 1} onClick={() => go(i + 1)} className="size-11 cursor-pointer rounded-full hover:bg-black/5 disabled:cursor-default disabled:opacity-25 sm:size-9">→</button>
      </nav>
    </>
  )
}
