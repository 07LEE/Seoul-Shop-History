// The explore screen keeps its state in the address, so a view can be shared or reloaded.
import type { Layer } from '@/components/hex-map'

export type Metric = 'net' | 'surv'
export type Unit = 'grid' | 'district'
export type Selected = { layer: Layer; key: string }
export type ExploreState = { metric: Metric; unit: Unit; grp: string; year: number; sel: Selected | null; cmp: string | null }

const LAYER = /^(dist|r\d+)$/

/** The explore state in the address, or null when the address asks for the story. Values out of range fall back to defaults. */
export function readExplore(groups: string[], startYear: number, lastYear: number): ExploreState | null {
  const p = new URLSearchParams(location.search)
  if (p.get('view') !== 'explore') return null
  const year = Number(p.get('year'))
  const [layer, key] = (p.get('sel') ?? '').split(':')
  return {
    metric: p.get('metric') === 'surv' ? 'surv' : 'net',
    unit: p.get('unit') === 'district' ? 'district' : 'grid',
    grp: groups.includes(p.get('grp') ?? '') ? p.get('grp')! : groups[0],
    year: Number.isInteger(year) && year >= startYear && year <= lastYear ? year : lastYear,
    sel: LAYER.test(layer) && key ? { layer: layer as Layer, key } : null,
    // A place kept for comparing: a coarse cell.
    cmp: /^[0-9a-f]{15}$/.test(p.get('cmp') ?? '') ? p.get('cmp') : null,
  }
}

export function writeExplore(s: ExploreState) {
  const p = new URLSearchParams({ view: 'explore', metric: s.metric, unit: s.unit, grp: s.grp, year: String(s.year) })
  if (s.sel) p.set('sel', `${s.sel.layer}:${s.sel.key}`)
  if (s.cmp) p.set('cmp', s.cmp)
  history.replaceState(null, '', `${location.pathname}?${p}`)
}

export function clearUrl() {
  history.replaceState(null, '', location.pathname)
}
