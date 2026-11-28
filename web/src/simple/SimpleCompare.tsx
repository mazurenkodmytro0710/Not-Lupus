import { useEffect, useState } from 'react'
import { api } from '../api'
import type { CaseInfo, Investigation, Naive, Truth } from '../types'
import { labelled } from './glossary'
import { whySentence } from './story'

export function SimpleCompare({ c }: { c: CaseInfo }) {
  const [naive, setNaive] = useState<Naive | null>(null)
  const [inv, setInv] = useState<Investigation | null>(null)
  const [truth, setTruth] = useState<Truth | null>(null)
  const [err, setErr] = useState(false)
  useEffect(() => {
    setTruth(null); setErr(false)
    Promise.all([api.naive(c.id, 'all'), api.investigate(c.id, 'all')]).then(([n, i]) => { setNaive(n); setInv(i) }).catch(() => setErr(true))
  }, [c.id])
  if (err) return <div className="simple"><p className="calm">Could not load this incident.</p></div>
  if (!naive || !inv) return <div className="simple"><p className="calm">Loading…</p></div>
  const mark = (svc: string) => (truth ? (truth.service === svc ? ' ✓' : ' ✗') : '')
  const same = naive.prediction === inv.diagnosis.root_cause
  return (
    <div className="simple">
      <div className="simple-title">{c.title}</div>
      <div className="vs">
        <section className={`vs-col ${truth ? (truth.service === naive.prediction ? 'vs-right' : 'vs-wrong') : ''}`}>
          <div className="vs-head">Obvious answer{mark(naive.prediction)}</div>
          <div className="vs-answer">{labelled(naive.prediction)}</div>
          <p>It is the busiest service — it uses the most CPU. Nothing else is checked.</p>
        </section>
        <section className={`vs-col ${truth ? (truth.service === inv.diagnosis.root_cause ? 'vs-right' : 'vs-wrong') : ''}`}>
          <div className="vs-head">Not Lupus{mark(inv.diagnosis.root_cause)}</div>
          <div className="vs-answer">{labelled(inv.diagnosis.root_cause)}</div>
          <p>{same ? 'It checked the obvious suspect against its own normal behaviour — and confirmed it. ' : ''}{whySentence(inv)}</p>
        </section>
      </div>
      <div className="vs-truth">
        {!truth ? <button className="btn-big" onClick={() => api.truth(c.id).then(setTruth).catch(() => setErr(true))}>Show the real answer</button>
          : <p>The real cause (benchmark answer key): <b>{labelled(truth.service)}</b></p>}
      </div>
    </div>
  )
}
