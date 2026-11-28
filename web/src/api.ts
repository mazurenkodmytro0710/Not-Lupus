import type { CaseInfo, EvalBundle, Investigation, Naive, Truth } from './types'

/** Where the last response came from: the live engine (FastAPI) or the precomputed offline bundle. */
export type Source = 'live' | 'offline'
type Listener = (s: Source) => void
const listeners = new Set<Listener>()
export const onSource = (l: Listener) => { listeners.add(l); return () => { listeners.delete(l) } }
const emit = (s: Source) => listeners.forEach((l) => l(s))

async function getJson<T>(url: string): Promise<T> {
  const r = await fetch(url, { cache: 'no-cache' }) // always revalidate: offline bundle files change when re-exported
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`)
  return (await r.json()) as T
}

/** Try the live API; on network error or 503 (no data locally) fall back to /demo/<file>. */
async function withFallback<T>(live: string, offline: string): Promise<T> {
  try {
    const v = await getJson<T>(live)
    emit('live')
    return v
  } catch (e) {
    try {
      const v = await getJson<T>(offline)
      emit('offline')
      return v
    } catch {
      throw e
    }
  }
}

const q = (mode: string, herring?: string | null) => `mode=${mode}${herring ? `&red_herring=${encodeURIComponent(herring)}` : ''}`
const herringFile = (herring?: string | null) => (herring ? `.herring.${herring}` : '')

export const api = {
  cases: () => withFallback<CaseInfo[]>('/api/cases', '/demo/cases.json'),
  investigate: (id: string, mode: string, herring?: string | null) =>
    withFallback<Investigation>(`/api/investigate/${id}?${q(mode, herring)}`, `/demo/${id}.${mode}${herringFile(herring)}.json`),
  naive: (id: string, mode: string) => withFallback<Naive>(`/api/naive/${id}?mode=${mode}`, `/demo/${id}.naive.${mode}.json`),
  truth: (id: string) => withFallback<Truth>(`/api/truth/${id}`, `/demo/${id}.truth.json`),
  evalResults: () => withFallback<EvalBundle>('/api/eval', '/demo/eval.json'),
}
