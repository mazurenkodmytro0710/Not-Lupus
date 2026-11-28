import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import type { CaseInfo, Investigation } from '../types'
import { confidenceWord, labelled, plainName, STATUS } from './glossary'
import { Help } from './Help'
import { ServiceGrid } from './ServiceGrid'
import { SimpleChart } from './SimpleChart'
import { clues, obviousStory, rejectedLine, whySentence } from './story'

const STEP_MS = 1400
const LAST = 4 // 1 what happened, 2 obvious suspect, 3 real cause, 4 verdict

function Verdict({ inv }: { inv: Investigation }) {
  const d = inv.diagnosis
  const conf = confidenceWord(d.confidence)
  return (
    <section className="verdict reveal">
      <div className="verdict-label">Root cause <Help term="rootCause" /></div>
      <h2 className="verdict-root">{labelled(d.root_cause)}</h2>
      <p className="verdict-why">{whySentence(inv)}</p>
      <div className={`conf conf-${conf.tone}`}>
        <span className="conf-word">Confidence: {conf.word}</span><Help term="confidence" />
        <div className="conf-track"><div className="conf-fill" style={{ width: `${Math.round(d.confidence * 100)}%` }} /></div>
      </div>
    </section>
  )
}

function WhatHappened({ inv }: { inv: Investigation }) {
  const s = inv.simple!
  const bad = s.services.filter((x) => x.status !== 'normal').length
  return (
    <section className="step reveal">
      <div className="step-no">Step 1</div>
      <h3>What happened</h3>
      <p className="lead"><b>{bad} of {s.services.length}</b> services started behaving unusually <Help term="unusual" /> after {s.start_utc}.</p>
      <ServiceGrid services={s.services} obvious={inv.obvious_suspect.service} />
      <div className="legend-row"><span className="dot dot-normal" /> normal <span className="dot dot-unusual" /> unusual <span className="dot dot-root" /> root cause <span className="muted">· brighter = more unusual for that service</span></div>
      {s.series && <SimpleChart series={s.series} />}
    </section>
  )
}

function ObviousSuspect({ inv }: { inv: Investigation }) {
  const st = obviousStory(inv)
  return (
    <section className="step reveal">
      <div className="step-no">Step 2</div>
      <h3>{st.correct ? 'The obvious suspect — and this time it is right' : "The obvious suspect — and why it's wrong"} <Help term="obvious" /></h3>
      <div className={`suspect-card ${st.correct ? 'sc-right' : 'sc-wrong'}`}>
        <div className="sc-badge">{st.correct ? STATUS.root : STATUS.rejected}</div>
        <p className="sc-head">{st.headline}</p>
        <p className="sc-but">{st.but}</p>
      </div>
    </section>
  )
}

function RealCause({ inv }: { inv: Investigation }) {
  const root = inv.diagnosis.root_cause
  const cs = clues(inv)
  const others = inv.hypotheses.filter((h) => h.service !== root && !h.is_obvious_suspect)
  return (
    <section className="step reveal">
      <div className="step-no">Step 3</div>
      <h3>The real cause: {plainName(root)}</h3>
      <ul className="clues">{cs.map((c, i) => <li key={i}><span className="clue-icon" aria-hidden>{c.icon}</span>{c.text}</li>)}</ul>
      {cs.length > 0 && (
        <div className="chain-simple" aria-label="evidence chain">
          {cs.map((c, i) => <span key={i} className="cs-step"><span className="cs-box">{c.icon} {c.short}</span><span className="cs-op">{i < cs.length - 1 ? '+' : '→'}</span></span>)}
          <span className="cs-box cs-cause">Root cause: {plainName(root)}</span>
        </div>
      )}
      {others.length > 0 && (
        <div className="others">
          <div className="others-title">Also checked and ruled out</div>
          {others.map((h) => <div key={h.service} className="other-row"><span className="ruled">{STATUS.rejected}</span> <b>{plainName(h.service)}</b> — {rejectedLine(h, root)}</div>)}
        </div>
      )}
      {!inv.sources.traces && <p className="calm">Call map unavailable for this system (no trace data). <Help term="callMap" /></p>}
    </section>
  )
}

export function SimpleView({ c }: { c: CaseInfo }) {
  const [inv, setInv] = useState<Investigation | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [stage, setStage] = useState(LAST)
  const timers = useRef<number[]>([])
  useEffect(() => {
    setInv(null); setErr(null); setStage(LAST)
    api.investigate(c.id, 'all').then(setInv).catch((e) => setErr(String(e)))
  }, [c.id])
  useEffect(() => () => timers.current.forEach(clearTimeout), [])
  const replay = () => {
    timers.current.forEach(clearTimeout)
    setStage(0)
    window.scrollTo({ top: 0, behavior: 'smooth' })
    timers.current = Array.from({ length: LAST }, (_, i) => window.setTimeout(() => setStage(i + 1), STEP_MS * (i + 1)))
  }
  if (err) return <div className="simple"><p className="calm">Could not load this incident. Try another one or switch to Expert view.</p></div>
  if (!inv) return <div className="simple"><p className="calm">Investigating…</p></div>
  if (!inv.simple) return <div className="simple"><p className="calm">This incident has no simple summary yet — please use Expert view.</p></div>
  return (
    <div className="simple">
      <div className="simple-top">
        <div className="simple-title">{c.title}</div>
        <button className="btn-big" onClick={replay}>▶ Replay the investigation</button>
      </div>
      {stage >= LAST && <Verdict inv={inv} />}
      {stage >= 1 && <WhatHappened inv={inv} />}
      {stage >= 2 && <ObviousSuspect inv={inv} />}
      {stage >= 3 && <RealCause inv={inv} />}
      {stage < LAST && <p className="calm thinking">Investigating…</p>}
    </div>
  )
}
