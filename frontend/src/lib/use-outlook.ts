import { useEffect, useState } from 'react'

import { fetchCellOutlook, type CellOutlook } from '@/lib/api'

/** The outlook of one group in one cell, or null while it loads. */
export function useOutlook(cell: string | null, grp: string) {
  const [o, setO] = useState<CellOutlook | null>(null)
  useEffect(() => {
    if (!cell) return
    const ctrl = new AbortController()
    fetchCellOutlook(cell, grp, ctrl.signal).then(setO).catch(() => {})
    return () => ctrl.abort()
  }, [cell, grp])
  return o && o.cell === cell && o.group === grp ? o : null
}
