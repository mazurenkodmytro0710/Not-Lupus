import { useEffect, useState } from 'react'
import { api, onSource, type Source } from './api'
import { Compare } from './components/Compare'
import { Dashboard } from './components/Dashboard'
import { Workspace } from './components/Workspace'
import type { CaseInfo } from './types'

type Tab = 'dashboard' | 'investigate' | 'compare'

export default function App() {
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

  return (
    <div className="app">
      <header className="top">
        <div className="brand"><span className="logo">✚</span> NOT LUPUS <span className="muted small">· incident investigation center</span></div>
        <nav>
          {(['dashboard', 'investigate', 'compare'] as Tab[]).map((t) => (
            <button key={t} className={`tab ${tab === t ? 'tab-on' : ''}`} onClick={() => setTab(t)}>
              {t === 'dashboard' ? 'Dashboard' : t === 'investigate' ? 'Investigation workspace' : 'Naive vs Not Lupus'}
            </button>
          ))}
        </nav>
        <div className="top-right">
          {tab !== 'dashboard' && (
            <>
              <select value={current?.id ?? ''} onChange={(e) => setCurrent(cases.find((c) => c.id === e.target.value) ?? null)}>
                {cases.map((c) => <option key={c.id} value={c.id}>{c.demo ? '★ ' : ''}{c.title}</option>)}
              </select>
              <select value={mode} onChange={(e) => setMode(e.target.value as 'all' | 'restricted')} title="candidate set">
                <option value="all">all services</option>
                <option value="restricted">restricted prior</option>
              </select>
            </>
          )}
          {source && <span className={`tag ${source === 'live' ? 'tag-green' : 'tag-amber'}`}>{source === 'live' ? 'LIVE ENGINE' : 'OFFLINE · precomputed'}</span>}
        </div>
      </header>
      <main>
        {err && <div className="error panel">Cannot reach the API or the offline bundle: {err}</div>}
        {tab === 'dashboard' && <Dashboard cases={cases} onOpen={open} />}
        {tab === 'investigate' && current && <Workspace c={current} mode={mode} />}
        {tab === 'compare' && current && <Compare c={current} mode={mode} />}
      </main>
      <footer className="muted small">The obvious suspect is not always the culprit. Investigate. Prove. Diagnose. · Data: RCAEval RE2 (public research benchmark)</footer>
    </div>
  )
}
