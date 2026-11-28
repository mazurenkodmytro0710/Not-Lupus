import { useEffect, useState } from 'react'
import { api, onSource, type Source } from './api'
import { Compare } from './components/Compare'
import { Dashboard } from './components/Dashboard'
import { Workspace } from './components/Workspace'
import { SimpleCompare } from './simple/SimpleCompare'
import { SimpleDashboard } from './simple/SimpleDashboard'
import { SimpleView } from './simple/SimpleView'
import type { CaseInfo } from './types'
import './simple/simple.css'

type Tab = 'dashboard' | 'investigate' | 'compare'
type View = 'simple' | 'expert'

const VIEW_KEY = 'notlupus.view'
const TAB_LABELS: Record<View, Record<Tab, string>> = {
  simple: { dashboard: 'Overview', investigate: 'Investigation', compare: 'Obvious answer vs Not Lupus' },
  expert: { dashboard: 'Dashboard', investigate: 'Investigation workspace', compare: 'Naive vs Not Lupus' },
}

function initialView(): View {
  return localStorage.getItem(VIEW_KEY) === 'expert' ? 'expert' : 'simple'
}

export default function App() {
  const [view, setView] = useState<View>(initialView)
  const [tab, setTab] = useState<Tab>('dashboard')
  const [cases, setCases] = useState<CaseInfo[]>([])
  const [current, setCurrent] = useState<CaseInfo | null>(null)
  const [mode, setMode] = useState<'all' | 'restricted'>('all')
  const [source, setSource] = useState<Source | null>(null)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => onSource(setSource), [])
  useEffect(() => {
    api.cases().then((cs) => { setCases(cs); setCurrent(cs.find((c) => c.demo) ?? cs[0] ?? null) }).catch((e) => setErr(String(e)))
  }, [])
  const open = (c: CaseInfo) => { setCurrent(c); setTab('investigate') }
  const switchView = (v: View) => { setView(v); localStorage.setItem(VIEW_KEY, v) }
  const isSimple = view === 'simple'

  return (
    <div className={`app ${isSimple ? 'app-simple' : ''}`}>
      <header className="top">
        <div className="brand"><span className="logo">✚</span> NOT LUPUS {!isSimple && <span className="muted small">· incident investigation center</span>}</div>
        <nav aria-label="Main navigation">
          {(['dashboard', 'investigate', 'compare'] as Tab[]).map((t) => (
            <button key={t} className={`tab ${tab === t ? 'tab-on' : ''}`} onClick={() => setTab(t)}>{TAB_LABELS[view][t]}</button>
          ))}
        </nav>
        <div className="top-right">
          {tab !== 'dashboard' && (
            <select value={current?.id ?? ''} onChange={(e) => setCurrent(cases.find((c) => c.id === e.target.value) ?? null)} aria-label="Incident">
              {cases.map((c) => <option key={c.id} value={c.id}>{c.demo ? '★ ' : ''}{c.title}</option>)}
            </select>
          )}
          {!isSimple && tab !== 'dashboard' && (
            <select value={mode} onChange={(e) => setMode(e.target.value as 'all' | 'restricted')} title="candidate set">
              <option value="all">all services</option>
              <option value="restricted">restricted prior</option>
            </select>
          )}
          <div className="view-switch" role="group" aria-label="View">
            <button className={isSimple ? 'vs-on' : ''} onClick={() => switchView('simple')} aria-pressed={isSimple}>Simple</button>
            <button className={!isSimple ? 'vs-on' : ''} onClick={() => switchView('expert')} aria-pressed={!isSimple}>Expert</button>
          </div>
          {source && !isSimple && <span className={`tag ${source === 'live' ? 'tag-green' : 'tag-amber'}`}>{source === 'live' ? 'LIVE ENGINE' : 'OFFLINE · precomputed'}</span>}
          {source === 'offline' && isSimple && <span className="tag tag-amber" title="Showing saved investigations of the prepared incidents">saved results</span>}
        </div>
      </header>
      <main>
        {err && <div className="error panel">Cannot reach the API or the offline bundle: {err}</div>}
        {isSimple && tab === 'dashboard' && <SimpleDashboard cases={cases} onOpen={open} />}
        {isSimple && tab === 'investigate' && current && <SimpleView key={current.id} c={current} />}
        {isSimple && tab === 'compare' && current && <SimpleCompare c={current} />}
        {!isSimple && tab === 'dashboard' && <Dashboard cases={cases} onOpen={open} />}
        {!isSimple && tab === 'investigate' && current && <Workspace c={current} mode={mode} />}
        {!isSimple && tab === 'compare' && current && <Compare c={current} mode={mode} />}
      </main>
      <footer className="muted small">The obvious suspect is not always the culprit. Investigate. Prove. Diagnose. · Data: RCAEval RE2 (public research benchmark)</footer>
    </div>
  )
}
