import { useEffect, useState } from 'react'
import { api } from '../api'
import type { CaseInfo, EvalBundle, ModeBlock, RunSummary } from '../types'

const pct = (x: number | undefined | null) => (x === undefined || x === null ? '—' : `${(x * 100).toFixed(1)}%`)
const METHODS = [['cpu', 'Naive (max CPU)'], ['nsigma', 'N-Sigma (metric-only, verified vs RCAEval code)'], ['baro', 'BARO (metric-only, verified vs RCAEval code)'], ['evidence', 'Evidence rule (main)'], ['notlupus', 'Not Lupus']] as const

function AccuracyTable({ block }: { block: ModeBlock }) {
  const faults = Object.keys(block.notlupus.per_fault)
  const systems = Object.keys(block.notlupus.per_system)
  return (
    <table className="tbl">
      <thead><tr><th>method</th><th>top-1</th><th>top-3</th><th>MRR</th>{faults.map((f) => <th key={f}>{f}</th>)}{systems.map((s) => <th key={s}>{s}</th>)}</tr></thead>
      <tbody>
        {METHODS.map(([k, label]) => {
          const m = block[k]
          if (!m) return null
          return (
            <tr key={k} className={k === 'notlupus' ? 'row-us' : ''}>
              <td>{label}</td><td><b>{pct(m.overall.top1)}</b></td><td>{pct(m.overall.top3)}</td><td>{m.overall.mrr.toFixed(3)}</td>
              {faults.map((f) => <td key={f}>{pct(m.per_fault[f]?.top1)}</td>)}
              {systems.map((s) => <td key={s}>{pct(m.per_system[s]?.top1)}</td>)}
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function RunBlock({ run, title, note }: { run: RunSummary; title: string; note?: string }) {
  const [mode, setMode] = useState<'all' | 'restricted'>('all')
  const b = run.summary.modes[mode]
  const ab = b.anti_bias
  return (
    <section className="panel">
      <h3>{title} <span className="muted small">— {run.n_cases} cases, top-1 per fault / system; engine layers {run.summary.layers}</span></h3>
      {note && <p className="muted small">{note}</p>}
      {b.gt_not_in_candidates ? <p className="small bad">In {b.gt_not_in_candidates} of {run.n_cases} cases the true service is not in this candidate set at all (they count as misses).</p> : null}
      <div className="ev-controls">
        <button className={`pill ${mode === 'all' ? 'pill-on' : ''}`} onClick={() => setMode('all')}>all services (no prior)</button>
        <button className={`pill ${mode === 'restricted' ? 'pill-on' : ''}`} onClick={() => setMode('restricted')}>restricted (15 known root-cause services)</button>
      </div>
      <AccuracyTable block={b} />
      <div className="tiles">
        <div className="tile tile-aux"><div className="tile-v">{pct(b.fault_type_accuracy)}</div><div className="tile-l">fault type (auxiliary; rule fitted on dev, overfits)</div></div>
        <div className="tile"><div className="tile-v">{ab.obvious_suspect_correct}/{ab.n}</div><div className="tile-l">obvious suspect was right</div></div>
        <div className="tile"><div className="tile-v">{ab.accepted_correctly}/{ab.accepted}</div><div className="tile-l">kept the obvious suspect, correctly</div></div>
        <div className="tile"><div className="tile-v">{ab.rejected_and_found_true_cause}/{ab.rejected}</div><div className="tile-l">rejected it and found the true cause</div></div>
      </div>
    </section>
  )
}

function NoiseBlock({ bundle }: { bundle: EvalBundle }) {
  const n = bundle.noise_holdout ?? bundle.noise_dev
  if (!n) return null
  const keys = ['all/cpu', 'all/evidence', 'all/notlupus', 'restricted/cpu', 'restricted/evidence', 'restricted/notlupus']
  return (
    <section className="panel">
      <h3>Robustness under controlled corruption <span className="muted small">— {n.split}, {n.n_cases} cases, top-1, engine layers {n.layers}</span></h3>
      <table className="tbl">
        <thead><tr><th>condition</th>{keys.map((k) => <th key={k}>{k.replace('notlupus', 'Not Lupus')}</th>)}</tr></thead>
        <tbody>
          {Object.entries(n.table).flatMap(([cond, row]) => {
            const label = cond.replace('@severe', ' — SEVERE').replace(/_/g, ' ')
            const rows = [<tr key={cond} className={cond.endsWith('@severe') ? 'row-severe' : ''}><td>{label}</td>{keys.map((k) => <td key={k} className={k.endsWith('notlupus') ? 'row-us' : ''}>{pct(row[k]?.top1)}</td>)}</tr>]
            if (row[keys[0]]?.fooled !== undefined) rows.push(<tr key={`${cond}-fooled`} className="row-fooled"><td>&nbsp;&nbsp;fooled by the decoy</td>{keys.map((k) => <td key={k}>{pct(row[k]?.fooled)}</td>)}</tr>)
            return rows
          })}
        </tbody>
      </table>
    </section>
  )
}

export function Dashboard({ cases, onOpen }: { cases: CaseInfo[]; onOpen: (c: CaseInfo) => void }) {
  const [bundle, setBundle] = useState<EvalBundle | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { api.evalResults().then(setBundle).catch((e) => setErr(String(e))) }, [])
  const systems = ['ob', 'ss', 'tt'].map((s) => ({ s, n: cases.filter((c) => c.system === s).length, name: cases.find((c) => c.system === s)?.system_name }))
  const headline = bundle?.holdout ?? bundle?.dev
  const hb = headline?.summary.modes.all
  return (
    <div>
      <div className="tiles hero">
        {systems.map((x) => <div className="tile" key={x.s}><div className="tile-v">{x.n}</div><div className="tile-l">{x.name} incidents</div></div>)}
        {hb && <>
          <div className="tile tile-us"><div className="tile-v">{pct(hb.notlupus.overall.top1)}</div><div className="tile-l">Not Lupus top-1 ({headline!.split}, all services)</div></div>
          <div className="tile"><div className="tile-v">{pct(hb.cpu.overall.top1)}</div><div className="tile-l">naive baseline top-1</div></div>
        </>}
      </div>
      <section className="panel">
        <h3>Prepared investigations</h3>
        <div className="demo-list">
          {cases.filter((c) => c.demo).map((c) => <button key={c.id} className="demo-card" onClick={() => onOpen(c)}><b>{c.title}</b><span className="muted small">{c.system_name} · {c.id}</span></button>)}
        </div>
      </section>
      {err && <div className="error panel">{err}</div>}
      {bundle?.holdout && <RunBlock run={bundle.holdout} title="Holdout accuracy (239 cases, run once)" />}
      {bundle?.re3 && <RunBlock run={bundle.re3} title="Out-of-distribution: RE3 (frozen engine, no tuning)"
        note="RE3 = code-level faults (f1–f5) on the same three systems; the engine was never designed or tuned on it. Fault-type accuracy is n/a (different fault taxonomy)." />}
      {bundle?.dev && <RunBlock run={bundle.dev} title="Dev accuracy (30 cases, used for tuning)" />}
      {bundle && <NoiseBlock bundle={bundle} />}
      <p className="muted small">All numbers are loaded from eval/results/*.json written by eval/run_all.py and eval/noise.py.</p>
    </div>
  )
}
