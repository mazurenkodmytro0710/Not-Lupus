import { useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import type { CaseInfo, Investigation } from '../types'
import { DepGraph } from './DepGraph'
import { Diagnosis } from './Diagnosis'
import { EvidenceContext } from './evidence'
import { EvidencePanel } from './EvidencePanel'
import { HypothesisBoard } from './HypothesisBoard'
import { Timeline } from './Timeline'

const STAGES = ['Incident detected', 'Obvious suspect', 'Hypotheses', 'Evidence investigation', 'Root cause', 'Explanation']
const STAGE_MS = 650

export function Workspace({ c, mode }: { c: CaseInfo; mode: string }) {
  const [inv, setInv] = useState<Investigation | null>(null)
  const [clean, setClean] = useState<Investigation | null>(null)
  const [herring, setHerring] = useState<string>('')
  const [stage, setStage] = useState(STAGES.length)
  const [err, setErr] = useState<string | null>(null)
  const [selected, select] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    setLoading(true); setErr(null); setHerring(''); select(null)
    api.investigate(c.id, mode).then((v) => { setInv(v); setClean(v); setStage(STAGES.length) }).catch((e) => setErr(String(e))).finally(() => setLoading(false))
  }, [c.id, mode])

  const runHerring = (svc: string) => {
    setHerring(svc); setLoading(true); setErr(null)
    api.investigate(c.id, mode, svc || null).then((v) => { setInv(v); setStage(STAGES.length) }).catch((e) => setErr(String(e))).finally(() => setLoading(false))
  }
  const replay = () => {
    setStage(0)
    STAGES.forEach((_, i) => setTimeout(() => setStage(i + 1), STAGE_MS * (i + 1)))
  }
  const ctx = useMemo(() => ({ byId: new Map((inv?.evidence ?? []).map((e) => [e.id, e])), selected, select }), [inv, selected])

  if (err) return <div className="error panel">Could not load investigation: {err}</div>
  if (!inv) return <div className="panel muted">{loading ? 'Investigating…' : 'Select a case'}</div>
  const promo = inv.layer_log.trace_promote
  const decoys = clean ? clean.ranking.filter((s) => s !== clean.diagnosis.root_cause).slice(0, 3) : []
  return (
    <EvidenceContext.Provider value={ctx}>
      <div className="stage-bar">
        {STAGES.map((s, i) => <div key={s} className={`stage ${i < stage ? 'stage-done' : ''} ${i === stage ? 'stage-now' : ''}`}><span>{i + 1}</span>{s}</div>)}
        <button className="btn" onClick={replay} title="Replays the engine's real output stage by stage">▶ Replay investigation</button>
      </div>
      <div className="toolbar">
        <div className="herring">
          <b>Red Herring mode</b> — plant a false lead (CPU burst + fake ERROR logs) on:
          <select value={herring} onChange={(e) => runHerring(e.target.value)}>
            <option value="">— none (clean data) —</option>
            {decoys.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          {loading && <span className="muted"> recomputing evidence…</span>}
          {inv.red_herring && clean && (
            <span className={`tag ${inv.diagnosis.root_cause === clean.diagnosis.root_cause ? 'tag-green' : 'tag-red'}`}>
              {inv.diagnosis.root_cause === clean.diagnosis.root_cause ? `diagnosis unchanged: ${inv.diagnosis.root_cause}` : `fooled: ${clean.diagnosis.root_cause} → ${inv.diagnosis.root_cause}`}
            </span>
          )}
        </div>
        <div className="muted small">sources: metrics {inv.sources.logs ? '· logs' : ''} {inv.sources.traces ? '· traces' : '· (no traces)'} · {inv.incident.n_candidates} candidates · engine layers {inv.layers}</div>
      </div>

      {stage >= 1 && (
        <section className="panel incident">
          <h3>1 · Incident</h3>
          <p>{inv.incident.detected ? `${inv.incident.n_deviating} of ${inv.incident.n_candidates} services deviate strongly from their own pre-incident baseline (top 10 shown): ` : 'No strong deviation detected. '}
            <span className="muted">{inv.incident.deviating_services.join(', ')}</span></p>
        </section>
      )}
      {stage >= 2 && (
        <section className={`panel suspect suspect-${stage >= 5 ? inv.obvious_suspect.verdict : 'pending'}`}>
          <h3>2 · Initial hypothesis (saved before investigating)</h3>
          <p>The obvious suspect is <b>{inv.obvious_suspect.service}</b> — {inv.obvious_suspect.basis}.
            {stage >= 5 && <> Verdict: <b className={inv.obvious_suspect.verdict === 'accepted' ? 'ok' : 'bad'}>{inv.obvious_suspect.verdict.toUpperCase()}</b>.</>}</p>
        </section>
      )}
      {stage >= 3 && <HypothesisBoard inv={inv} revealed={stage >= 5} />}
      {stage >= 4 && (
        <div className="two-col">
          <div className="col-main">
            <DepGraph inv={inv} onlyDegradedContext />
            <Timeline inv={inv} />
            {promo && <section className="panel note">Trace reasoning: calls slow down at <b>{promo.deepest_slow}</b> while its own outbound calls stay normal, so the fault lies in {promo.deepest_slow} or its direct callees ({promo.locus.join(', ')}). That rules out the metrics leader <b>{promo.over}</b>; <b>{promo.service}</b> (#{promo.from_rank} on metrics/logs) is the strongest suspect inside that locus.</section>}
          </div>
          <EvidencePanel inv={inv} />
        </div>
      )}
      {stage >= 5 && <Diagnosis inv={inv} caseId={c.id} />}
    </EvidenceContext.Provider>
  )
}
