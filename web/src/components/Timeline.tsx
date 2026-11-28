import { useContext } from 'react'
import type { Investigation } from '../types'
import { EvidenceContext } from './evidence'

const ROW = 26, LEFT = 210, RIGHT = 30, TOP = 30

/** When did each candidate leave its own baseline? t = seconds relative to the incident start. */
export function Timeline({ inv }: { inv: Investigation }) {
  const { select, selected } = useContext(EvidenceContext)
  const events = inv.timeline.filter((e) => e.kind === 'onset')
  const width = 900
  if (!events.length) return <section className="panel"><h3>Evidence timeline</h3><p className="muted">No sustained upward deviation detected.</p></section>
  const ts = events.map((e) => e.t)
  const t0 = Math.min(-60, ...ts), t1 = Math.max(60, ...ts) + 20
  const x = (t: number) => LEFT + ((t - t0) / (t1 - t0)) * (width - LEFT - RIGHT)
  const height = TOP + events.length * ROW + 20
  const ticks = Array.from({ length: 7 }, (_, i) => Math.round(t0 + ((t1 - t0) * i) / 6))
  return (
    <section className="panel">
      <h3>Evidence timeline <span className="muted small">— onset of each service's first sustained anomaly (order is evidence of propagation, not proof of cause)</span></h3>
      <svg viewBox={`0 0 ${width} ${height}`} className="timeline" role="img" aria-label="Anomaly onset timeline">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={TOP - 8} y2={height - 14} className="tl-grid" />
            <text x={x(t)} y={height - 2} className="tl-tick">{t > 0 ? `+${t}` : t}s</text>
          </g>
        ))}
        <line x1={x(0)} x2={x(0)} y1={TOP - 14} y2={height - 14} className="tl-inject" />
        <text x={x(0) + 4} y={TOP - 16} className="tl-inject-label">incident start</text>
        {events.map((e, i) => {
          const y = TOP + i * ROW + ROW / 2
          const cls = e.root ? 'tl-root' : e.obvious ? 'tl-obvious' : 'tl-other'
          const isSel = selected === e.evidence
          return (
            <g key={e.service} className="tl-row" onClick={() => e.evidence && select(isSel ? null : e.evidence)}>
              <text x={LEFT - 10} y={y + 4} className={`tl-label ${cls}`} textAnchor="end">{e.service}</text>
              <line x1={x(e.t)} x2={width - RIGHT} y1={y} y2={y} className={`tl-bar ${cls}`} />
              <circle cx={x(e.t)} cy={y} r={isSel ? 8 : 6} className={`tl-dot ${cls}`} />
              <text x={x(e.t) + 10} y={y - 7} className="tl-note">{e.t >= 0 ? '+' : ''}{e.t.toFixed(0)}s · {e.metric}</text>
            </g>
          )
        })}
      </svg>
      <div className="legend"><span className="lg lg-root" /> diagnosed root cause <span className="lg lg-obvious" /> obvious suspect <span className="lg lg-other" /> other services</div>
    </section>
  )
}
