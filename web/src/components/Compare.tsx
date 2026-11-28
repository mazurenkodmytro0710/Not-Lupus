import { useEffect, useState } from 'react'
import { api } from '../api'
import type { CaseInfo, Investigation, Naive, Truth } from '../types'

export function Compare({ c, mode }: { c: CaseInfo; mode: string }) {
  const [naive, setNaive] = useState<Naive | null>(null)
  const [inv, setInv] = useState<Investigation | null>(null)
  const [truth, setTruth] = useState<Truth | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    setTruth(null); setErr(null)
    Promise.all([api.naive(c.id, mode), api.investigate(c.id, mode)]).then(([n, i]) => { setNaive(n); setInv(i) }).catch((e) => setErr(String(e)))
  }, [c.id, mode])
  if (err) return <div className="error panel">{err}</div>
  if (!naive || !inv) return <div className="panel muted">Loading…</div>
  const maxCpu = Math.max(...naive.ranking.map((r) => r.mean_cpu), 1e-9)
  const verdict = (svc: string) => (truth ? (truth.service === svc ? 'truth-hit' : 'truth-miss') : '')
  return (
    <div className="compare">
      <section className={`panel cmp ${verdict(naive.prediction)}`}>
        <h3>Naive baseline</h3>
        <p className="muted">Blame the service that looks the busiest: {naive.method}.</p>
        <div className="cmp-answer">{naive.prediction}</div>
        <div className="bars">
          {naive.ranking.map((r) => (
            <div key={r.service} className="bar-row"><span>{r.service}</span><div className="bar"><div style={{ width: `${(100 * r.mean_cpu) / maxCpu}%` }} /></div><code>{r.mean_cpu.toPrecision(3)}</code></div>
          ))}
        </div>
        <p className="muted small">No baseline comparison, no hypotheses, no explanation.</p>
      </section>
      <section className={`panel cmp ${verdict(inv.diagnosis.root_cause)}`}>
        <h3>Not Lupus</h3>
        <p className="muted">Tests the obvious suspect, cross-examines alternatives with metrics, logs and traces.</p>
        <div className="cmp-answer">{inv.diagnosis.root_cause} <span className="small muted">(confidence {Math.round(inv.diagnosis.confidence * 100)}%; likely fault {inv.diagnosis.fault_type}, auxiliary)</span></div>
        <ol className="narrative">{inv.explanation.slice(0, 5).map((s, i) => <li key={i}>{s.text}</li>)}</ol>
      </section>
      <div className="cmp-truth">
        {!truth ? <button className="btn" onClick={() => api.truth(c.id).then(setTruth).catch((e) => setErr(String(e)))}>Reveal ground truth</button>
          : <div>Ground truth (RCAEval label): <b>{truth.service}</b> ({truth.fault}) — naive {truth.service === naive.prediction ? '✔' : '✖'}, Not Lupus {truth.service === inv.diagnosis.root_cause ? '✔' : '✖'}</div>}
      </div>
    </div>
  )
}
