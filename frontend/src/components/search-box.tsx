import { useEffect, useId, useState } from 'react'
import { Search } from 'lucide-react'

import { fetchCellSearch, type CellHit, type DistrictCollection } from '@/lib/api'
import { num } from '@/lib/format'

type District = DistrictCollection['features'][number]
type Hit = { kind: 'cell'; cell: CellHit } | { kind: 'dist'; dist: District }

const DEBOUNCE_MS = 200
const MAX_DISTRICTS = 5

/** Finds a neighborhood cell or a district by name. Arrow keys move, Enter picks, Escape closes. */
export function SearchBox({ districts, withDistricts, onCell, onDistrict }: {
  districts: DistrictCollection
  withDistricts: boolean
  onCell: (hit: CellHit) => void
  onDistrict: (d: District) => void
}) {
  const id = useId()
  const [text, setText] = useState('')
  const [cells, setCells] = useState<CellHit[]>([])
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const q = text.trim()

  useEffect(() => {
    if (!q) return
    const ctrl = new AbortController()
    const t = setTimeout(() => fetchCellSearch(q, ctrl.signal).then(setCells).catch(() => {}), DEBOUNCE_MS)
    return () => { clearTimeout(t); ctrl.abort() }
  }, [q])

  const hits: Hit[] = q ? [
    ...cells.map((cell) => ({ kind: 'cell' as const, cell })),
    ...(withDistricts ? districts.features.filter((d) => d.properties.name.includes(q)).slice(0, MAX_DISTRICTS).map((dist) => ({ kind: 'dist' as const, dist })) : []),
  ] : []
  const shown = open && hits.length > 0

  const pick = (h: Hit) => {
    if (h.kind === 'cell') onCell(h.cell)
    else onDistrict(h.dist)
    setText('')
    setOpen(false)
  }

  return (
    <div className="relative">
      <Search className="text-muted-foreground pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2" />
      <input
        type="search" role="combobox" aria-label="동네·상권 검색" placeholder="동네·상권 검색"
        aria-expanded={shown} aria-controls={`${id}-list`} aria-activedescendant={shown ? `${id}-${active}` : undefined}
        value={text}
        onChange={(e) => { setText(e.target.value); setOpen(true); setActive(0) }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault()
            setActive((a) => (a + (e.key === 'ArrowDown' ? 1 : hits.length - 1)) % Math.max(1, hits.length))
          } else if (e.key === 'Enter' && shown) pick(hits[Math.min(active, hits.length - 1)])
          else if (e.key === 'Escape') setOpen(false)
        }}
        className="w-[150px] rounded-[9px] bg-black/5 py-1.5 pr-2 pl-7 text-[13px] outline-none focus-visible:ring-2 focus-visible:ring-black/20 sm:w-[170px]"
      />
      {shown && (
        <ul id={`${id}-list`} role="listbox" className="glass absolute top-full left-0 z-20 mt-1.5 max-h-72 w-64 overflow-y-auto py-1">
          {hits.map((h, i) => (
            <li key={h.kind === 'cell' ? h.cell.cell : h.dist.properties.trdar_cd} id={`${id}-${i}`} role="option" aria-selected={i === active}
              onMouseDown={(e) => { e.preventDefault(); pick(h) }} onMouseEnter={() => setActive(i)}
              className={`flex cursor-pointer justify-between gap-2 px-3 py-1.5 text-[13px] ${i === active ? 'bg-black/5' : ''}`}>
              {h.kind === 'cell'
                ? <><span>{h.cell.name} 일대</span><span className="text-muted-foreground text-xs whitespace-nowrap">영업 {num(h.cell.open_end)}곳</span></>
                : <><span>{h.dist.properties.name}</span><span className="text-muted-foreground text-xs whitespace-nowrap">상권 · {h.dist.properties.gu}</span></>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
