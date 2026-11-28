import { useEffect, useState } from 'react'
import { api } from '../api'
import type { CaseInfo, EvalBundle } from '../types'
import { Help } from './Help'

const outOf10 = (x: number) => Math.round(x * 10)
const pct = (x: number) => `${Math.round(x * 100)}%`

/** Every number comes from eval/results (holdout = 239 unseen incidents, RE3 = 90 never-seen ones). */
export function SimpleDashboard({ cases, onOpen }: { cases: CaseInfo[]; onOpen: (c: CaseInfo) => void }) {
  const [b, setB] = useState<EvalBundle | null>(null)
  const [err, setErr] = useState(false)
  useEffect(() => { api.evalResults().then(setB).catch(() => setErr(true)) }, [])
  const h = b?.holdout?.summary.modes.all
  const rh = b?.noise_holdout?.table.red_herring
  const re3 = b?.re3?.summary.modes.all
  return (
    <div className="simple">
      {h && (
        <section className="hero reveal">
          <p className="hero-main">Finds the real cause in <b>{outOf10(h.notlupus.overall.top1)} of 10</b> incidents.</p>
          <p className="hero-sub">The obvious approach — blame the busiest service — gets <b>{outOf10(h.cpu.overall.top1)} of 10</b>.</p>
          <p className="hero-note">Tested on {b!.holdout!.n_cases} incidents the system had never seen.</p>
        </section>
      )}
      <div className="cards3">
        {h && <div className="card3 reveal"><div className="c3-big">{h.anti_bias.rejected_and_found_true_cause} of {h.anti_bias.rejected}</div>
          <p>Rejected the obvious suspect <Help term="obvious" /> {h.anti_bias.rejected} times — and found the real cause {h.anti_bias.rejected_and_found_true_cause} times.</p></div>}
        {rh && <div className="card3 reveal"><div className="c3-big">{pct(rh['all/evidence'].fooled ?? 0)} → {pct(rh['all/notlupus'].fooled ?? 0)}</div>
          <p>Not fooled by fake clues: when we plant a false lead, a simpler rule falls for it {pct(rh['all/evidence'].fooled ?? 0)} of the time, Not Lupus {pct(rh['all/notlupus'].fooled ?? 0)}.</p></div>}
        {re3 && <div className="card3 reveal"><div className="c3-big">{pct(re3.notlupus.overall.top1)}</div>
          <p>Works on new, unseen data: {b!.re3!.n_cases} incidents of a different kind, with no re-tuning.</p></div>}
      </div>
      {err && <p className="calm">Results are not available right now.</p>}
      <section className="step">
        <h3>See it investigate</h3>
        <div className="demo-big">
          {cases.filter((c) => c.demo).map((c) => <button key={c.id} className="demo-tile" onClick={() => onOpen(c)}>{c.title}<span>{c.system_name}</span></button>)}
        </div>
      </section>
      <p className="calm small">All detailed tables are in Expert view.</p>
    </div>
  )
}
