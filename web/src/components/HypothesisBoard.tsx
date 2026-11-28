import type { Hypothesis, Investigation } from '../types'
import { Chips } from './evidence'

const VERDICT = { for: { icon: '✔', cls: 'v-for', label: 'supports' }, against: { icon: '✖', cls: 'v-against', label: 'refutes' }, neutral: { icon: '•', cls: 'v-neutral', label: 'neutral' } }
const CHECK_NAMES: Record<string, string> = {
  deviation: 'Deviation from own baseline', already_high: 'Was it already high?', onset: 'Temporal precedence',
  victim: 'Victim of a callee?', trace_self: 'Trace self-degradation',
}

function HypothesisCard({ h, revealed }: { h: Hypothesis; revealed: boolean }) {
  const status = !revealed ? 'pending' : h.status
  return (
    <div className={`hyp hyp-${status} ${h.is_obvious_suspect ? 'hyp-obvious' : ''}`}>
      <div className="hyp-head">
        <div>
          {h.is_obvious_suspect && <span className="tag tag-amber">OBVIOUS SUSPECT</span>}
          <h4>{h.service}</h4>
          <div className="muted small">rank #{h.rank} · score {h.score.toPrecision(3)} · signal {h.top_signal ?? '—'}</div>
        </div>
        <span className={`status status-${status}`}>{status === 'pending' ? 'UNDER REVIEW' : status === 'confirmed' ? 'CONFIRMED' : 'REJECTED'}</span>
      </div>
      <ul className="checks">
        {h.checks.map((c, i) => (
          <li key={i} className={VERDICT[c.verdict].cls}>
            <span className="v-icon" title={VERDICT[c.verdict].label}>{VERDICT[c.verdict].icon}</span>
            <div><b>{CHECK_NAMES[c.check] ?? c.check}:</b> {c.text} <Chips ids={c.evidence} /></div>
          </li>
        ))}
      </ul>
      {revealed && <div className="hyp-reason">{h.status === 'confirmed' ? 'Why kept: ' : 'Why rejected: '}{h.reason}</div>}
    </div>
  )
}

export function HypothesisBoard({ inv, revealed }: { inv: Investigation; revealed: boolean }) {
  const obvious = inv.hypotheses.filter((h) => h.is_obvious_suspect)
  const rest = inv.hypotheses.filter((h) => !h.is_obvious_suspect)
  return (
    <section className="panel">
      <h3>Hypothesis board <span className="muted small">— the obvious suspect is tested first, then every alternative is cross-examined</span></h3>
      <div className="hyp-grid">
        {[...obvious, ...rest].map((h) => <HypothesisCard key={h.service} h={h} revealed={revealed} />)}
      </div>
    </section>
  )
}
