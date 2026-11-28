import { useContext, useState } from 'react'
import { api } from '../api'
import type { Investigation, Truth } from '../types'
import { Chips, EvidenceContext } from './evidence'

function shortText(text: string) {
  return text.length > 70 ? `${text.slice(0, 68)}…` : text
}

export function Diagnosis({ inv, caseId }: { inv: Investigation; caseId: string }) {
  const { byId } = useContext(EvidenceContext)
  const [truth, setTruth] = useState<Truth | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const d = inv.diagnosis
  const chain = d.evidence_chain.map((id) => byId.get(id)).filter(Boolean)
  const pct = Math.round(d.confidence * 100)
  const hit = truth ? truth.service === d.root_cause : null
  return (
    <section className="panel diagnosis">
      <h3>Final diagnosis</h3>
      <div className="dx-top">
        <div>
          <div className="muted small">ROOT CAUSE</div>
          <div className="dx-root">{d.root_cause}</div>
          <div className="dx-fault">likely fault type <span className="tag tag-amber" title="Auxiliary signal: the fault-type rule was fitted on 30 dev cases and is right only 67–69 % of the time on the 239 holdout cases. The root-cause service does not depend on it.">AUXILIARY · 67–69 % on holdout</span>: <b>{d.fault_type}</b> <span className="muted">— {d.fault_reason}</span></div>
        </div>
        <div className="dx-conf">
          <div className="muted small">CONFIDENCE (deterministic)</div>
          <div className="conf-bar"><div style={{ width: `${pct}%` }} /></div>
          <div className="small"><b>{pct}%</b> = 0.5 × separation {d.confidence_parts.separation} + 0.5 × check agreement {d.confidence_parts.agreement}</div>
        </div>
      </div>
      <div className="chain">
        {chain.map((e, i) => (
          <span key={e!.id} className="chain-step">
            <span className={`chain-box ev-${e!.source}`} title={e!.text}><code>{e!.id}</code><span>{shortText(e!.text)}</span></span>
            <span className="chain-op">{i < chain.length - 1 ? '+' : '→'}</span>
          </span>
        ))}
        <span className="chain-box chain-cause"><b>{d.root_cause}</b><span className="muted">root-cause service</span></span>
      </div>
      <ol className="narrative">
        {inv.explanation.map((s, i) => <li key={i}>{s.text} <Chips ids={s.evidence} /></li>)}
      </ol>
      <div className="dx-reco"><b>Recommended next step:</b> {d.recommendation}</div>
      <div className="dx-truth">
        {!truth && <button className="btn" onClick={() => api.truth(caseId).then(setTruth).catch((e) => setErr(String(e)))}>Reveal ground truth (RCAEval label)</button>}
        {truth && (
          <div className={`truth ${hit ? 'truth-hit' : 'truth-miss'}`}>
            {hit ? '✔ Correct' : '✖ Miss'} — label: <b>{truth.service}</b> ({truth.fault}), case <code>{truth.case_id}</code> [{truth.split} split]
          </div>
        )}
        {err && <div className="error">{err}</div>}
      </div>
    </section>
  )
}
