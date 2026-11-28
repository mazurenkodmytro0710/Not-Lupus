/** Turns an investigation (real engine output) into short plain-English statements for the Simple view. */
import type { EvidenceItem, Hypothesis, Investigation } from '../types'
import { labelled, metricWord, plainName, times } from './glossary'

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

export type Icon = '📈' | '📄' | '🔗' | '⏱'
export interface Clue { icon: Icon; text: string; short: string }

const item = (inv: Investigation, id: string) => inv.evidence.find((e) => e.id === id) as (EvidenceItem & Record<string, number>) | undefined
const rootHyp = (inv: Investigation) => inv.hypotheses.find((h) => h.service === inv.diagnosis.root_cause) as Hypothesis
const scoreOf = (inv: Investigation, s: string) =>
  inv.simple?.services.find((x) => x.service === s)?.score ?? inv.hypotheses.find((h) => h.service === s)?.score ?? 0

/** Largest metric jump of a service, as "x times its normal level". */
function bestMetric(inv: Investigation, s: string): { metric: string; factor: number } | null {
  const items = inv.evidence.filter((e) => e.service === s && e.kind === 'metric_delta') as (EvidenceItem & { metric: string; rel_change: number })[]
  if (!items.length) return null
  const top = items.reduce((a, b) => (b.rel_change > a.rel_change ? b : a))
  return { metric: top.metric, factor: 1 + top.rel_change }
}

export function whySentence(inv: Investigation): string {
  const root = inv.diagnosis.root_cause
  const name = plainName(root)
  const promo = inv.layer_log.trace_promote
  if (promo && promo.service === root) {
    return `Requests started slowing down at the ${plainName(root)} service while everything it relies on stayed normal, so the problem starts there.`
  }
  const h = rootHyp(inv)
  if (h?.top_signal?.startsWith('log:')) return `Its logs suddenly filled with new kinds of messages, and its measurements changed with them — more than for any other service.`
  const m = bestMetric(inv, root)
  if (m) return `The ${name} service's ${metricWord(m.metric)} rose to ${times(m.factor)} its normal level — more unusual than any other service, and nothing it depends on explains it.`
  return `The ${name} service changed more, compared with its own normal behaviour, than any other service.`
}

export interface SuspectStory { service: string; correct: boolean; headline: string; but: string }
export function obviousStory(inv: Investigation): SuspectStory {
  const obv = inv.obvious_suspect.service
  const root = inv.diagnosis.root_cause
  const headline = `Most people would blame ${labelled(obv)}: it uses the most CPU of all services.`
  if (obv === root) {
    return { service: obv, correct: true, headline, but: `And this time they would be right: its own load really did jump far above its normal level, so Not Lupus keeps it.` }
  }
  const cpu = item(inv, `m.${obv}.cpu`) as (EvidenceItem & { rel_change: number }) | undefined
  const already = cpu && cpu.rel_change < 0.2
  const ratio = scoreOf(inv, root) / Math.max(scoreOf(inv, obv), 1e-6)
  const first = already ? `But it was already this busy before the problem started — busy is not the same as broken.` : `But compared with its own normal level it changed far less.`
  const more = ratio >= 1.5 ? ` Measured against each service's own normal, ${plainName(root)} changed ${ratio > 100 ? 'over 100×' : times(ratio)} more.` : ''
  return { service: obv, correct: false, headline, but: first + more }
}

export function clues(inv: Investigation): Clue[] {
  const root = inv.diagnosis.root_cause
  const name = plainName(root)
  const h = rootHyp(inv)
  const out: Clue[] = []
  const metrics = inv.evidence.filter((e) => e.service === root && e.kind === 'metric_delta') as (EvidenceItem & { metric: string; rel_change: number })[]
  const jumps = metrics.filter((m) => m.rel_change >= 0.5).sort((a, b) => b.rel_change - a.rel_change)
  if (h?.top_signal?.startsWith('log:')) {
    const log = inv.evidence.find((e) => e.service === root && e.kind === 'log_template') as (EvidenceItem & { before: number; after: number }) | undefined
    if (log) out.push({ icon: '📄', text: `${cap(name)}'s logs suddenly filled with a new kind of message (${log.before} → ${log.after} lines).`, short: 'Log storm' })
  }
  if (jumps[0]) out.push({ icon: '📈', text: `${cap(name)}'s ${metricWord(jumps[0].metric)} jumped to ${times(1 + jumps[0].rel_change)} its normal level.`, short: `${metricWord(jumps[0].metric)} ${times(1 + jumps[0].rel_change)}` })
  const onset = h?.checks.find((c) => c.check === 'onset' && c.verdict === 'for')
  if (onset) out.push({ icon: '⏱', text: `It was among the first services to go wrong after the incident began.`, short: 'Went wrong first' })
  const self = h?.checks.find((c) => c.check === 'trace_self' && c.verdict === 'for')
  const sItem = item(inv, `s.${root}`) as (EvidenceItem & { in_change: number }) | undefined
  if (self && sItem) out.push({ icon: '🔗', text: `Requests to it became ${times(1 + sItem.in_change)} slower, while the services it relies on stayed normal.`, short: 'Slow at the source' })
  const victims = inv.hypotheses.filter((x) => x.service !== root && x.checks.some((c) => c.check === 'victim' && c.evidence.some((e) => e.endsWith(`>${root}`))))
  if (victims.length) out.push({ icon: '🔗', text: `${cap(victims.map((v) => plainName(v.service)).join(' and '))} slowed down only because ${victims.length > 1 ? 'they wait' : 'it waits'} for ${name}.`, short: 'Others wait for it' })
  if (jumps[1] && out.length < 4) out.push({ icon: '📈', text: `Its ${metricWord(jumps[1].metric)} rose too (${times(1 + jumps[1].rel_change)} normal).`, short: `${metricWord(jumps[1].metric)} up` })
  return out.slice(0, 4)
}

export function rejectedLine(h: Hypothesis, root: string): string {
  if (h.checks.some((c) => c.check === 'victim' && c.verdict === 'against')) return `slowed down because of what it calls, not by itself`
  if (h.checks.some((c) => c.check === 'already_high' && c.verdict === 'against')) return `was already this busy before the problem`
  return `changed much less than ${plainName(root)}`
}
