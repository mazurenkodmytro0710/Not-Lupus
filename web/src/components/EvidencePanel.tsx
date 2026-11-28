import { useContext, useEffect, useMemo, useRef, useState } from 'react'
import type { Investigation } from '../types'
import { EvidenceContext } from './evidence'

/** Every observation the engine computed, with its id. Hypotheses and the diagnosis cite these ids. */
export function EvidencePanel({ inv }: { inv: Investigation }) {
  const { selected, select } = useContext(EvidenceContext)
  const [filter, setFilter] = useState('')
  const [source, setSource] = useState<'all' | 'metric' | 'log' | 'trace'>('all')
  const cited = useMemo(() => new Set(inv.hypotheses.flatMap((h) => h.checks.flatMap((c) => c.evidence)).concat(inv.diagnosis.evidence_chain)), [inv])
  const [citedOnly, setCitedOnly] = useState(true)
  const items = inv.evidence.filter((e) => (source === 'all' || e.source === source) && (!citedOnly || cited.has(e.id) || e.id === selected)
    && (!filter || `${e.id} ${e.text}`.toLowerCase().includes(filter.toLowerCase())))
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (selected) ref.current?.querySelector(`[data-id="${CSS.escape(selected)}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [selected])
  return (
    <section className="panel evidence-panel">
      <h3>Evidence <span className="muted small">{inv.evidence.length} observations · {cited.size} cited</span></h3>
      <div className="ev-controls">
        <input placeholder="filter…" value={filter} onChange={(e) => setFilter(e.target.value)} />
        {(['all', 'metric', 'log', 'trace'] as const).map((s) => (
          <button key={s} className={`pill ${source === s ? 'pill-on' : ''}`} onClick={() => setSource(s)}>{s}</button>
        ))}
        <label className="small"><input type="checkbox" checked={citedOnly} onChange={(e) => setCitedOnly(e.target.checked)} /> cited only</label>
      </div>
      <div className="ev-list" ref={ref}>
        {items.slice(0, 300).map((e) => (
          <div key={e.id} data-id={e.id} className={`ev-item ev-${e.source} ${selected === e.id ? 'ev-selected' : ''}`} onClick={() => select(selected === e.id ? null : e.id)}>
            <code>{e.id}</code>
            <span>{e.text}</span>
          </div>
        ))}
        {!items.length && <p className="muted">No evidence matches.</p>}
      </div>
    </section>
  )
}
