import { createContext, useContext } from 'react'
import type { EvidenceItem } from '../types'

export interface EvidenceCtx { byId: Map<string, EvidenceItem>; selected: string | null; select: (id: string | null) => void }
export const EvidenceContext = createContext<EvidenceCtx>({ byId: new Map(), selected: null, select: () => {} })

const SOURCE_ICON: Record<string, string> = { metric: '◆', log: '≡', trace: '⇢' }

/** A clickable reference to one evidence item; the hover title shows the underlying observation. */
export function EvidenceChip({ id }: { id: string }) {
  const { byId, selected, select } = useContext(EvidenceContext)
  const item = byId.get(id)
  if (!item) return null
  return (
    <button
      className={`chip chip-${item.source} ${selected === id ? 'chip-selected' : ''}`}
      title={item.text}
      onClick={() => select(selected === id ? null : id)}
    >
      <span className="chip-icon">{SOURCE_ICON[item.source]}</span>
      {id}
    </button>
  )
}

export function Chips({ ids }: { ids: string[] }) {
  if (!ids.length) return null
  return <span className="chips">{ids.map((i) => <EvidenceChip key={i} id={i} />)}</span>
}
