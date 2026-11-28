export type Verdict = 'for' | 'against' | 'neutral'

export interface Check { check: string; verdict: Verdict; evidence: string[]; text: string }

export interface Hypothesis {
  service: string; rank: number; base_rank: number; score: number; top_signal: string | null
  is_obvious_suspect: boolean; status: 'confirmed' | 'rejected'; checks: Check[]
  supporting: string[]; refuting: string[]; reason: string
}

export interface EvidenceItem {
  id: string; service: string; source: 'metric' | 'log' | 'trace'; kind: string; text: string
  [k: string]: unknown
}

export interface GraphNode { id: string; candidate: boolean; root: boolean; obvious: boolean; score: number | null; onset_s: number | null }
export interface GraphEdge { id: string; source: string; target: string; rel: number | null; degraded: boolean; p50_before_ms: number | null; p50_after_ms: number | null }
export interface TimelineEvent { t: number; service: string | null; kind: string; text: string; metric?: string; evidence?: string; root?: boolean; obvious?: boolean }

export interface Investigation {
  case_id: string; mode: 'all' | 'restricted'; layers: string; red_herring: string | null
  window: { start: number; inject_time: number; end: number }
  sources: { metrics: boolean; logs: boolean; traces: boolean }
  incident: { detected: boolean; deviating_services: string[]; n_deviating: number; n_candidates: number }
  obvious_suspect: { service: string; basis: string; verdict: 'accepted' | 'rejected'; evidence: string[] }
  hypotheses: Hypothesis[]
  ranking: string[]; base_ranking: string[]
  layer_log: { trace_promote?: { service: string; from_rank: number; over: string; deepest_slow: string; locus: string[] } | null; trace_locus?: { service: string; locus: string[]; self_degradation: number } | null }
  diagnosis: { root_cause: string; fault_type: string; fault_reason: string; confidence: number
    confidence_parts: { separation: number; agreement: number; formula: string }
    evidence_chain: string[]; recommendation: string }
  explanation: { text: string; evidence: string[] }[]
  evidence: EvidenceItem[]
  graph: { available: boolean; nodes: GraphNode[]; edges: GraphEdge[] }
  timeline: TimelineEvent[]
  simple?: SimpleExtras
}

export interface SimpleService { service: string; score: number; status: 'root' | 'unusual' | 'normal' }
export interface SimpleLine { service: string; metric: string; role: 'root' | 'obvious' | 'other'; values: (number | null)[] }
export interface SimpleExtras {
  services: SimpleService[]; unusual_min: number; start_utc: string
  series: { step_s: number; t: number[]; lines: SimpleLine[] } | null
}

export interface CaseInfo { id: string; system: string; system_name: string; split: string; demo: boolean; title: string }
export interface Naive { method: string; prediction: string; ranking: { service: string; mean_cpu: number }[] }
export interface Truth { id: string; case_id: string; service: string; fault: string; system: string; split: string; source: string }

export interface Metric { n: number; top1: number; top3: number; mrr: number }
export interface MethodSummary { overall: Metric; per_system: Record<string, Metric>; per_fault: Record<string, Metric> }
export interface ModeBlock {
  cpu: MethodSummary; nsigma: MethodSummary; baro: MethodSummary; evidence: MethodSummary; notlupus: MethodSummary; fault_type_accuracy: number | null; gt_not_in_candidates?: number
  anti_bias: { n: number; obvious_suspect_correct: number; accepted: number; accepted_correctly: number; rejected: number; rejected_correctly: number; rejected_and_found_true_cause: number }
}
export interface RunSummary { split: string; n_cases: number; summary: { layers: string; modes: { all: ModeBlock; restricted: ModeBlock } } }
export interface NoiseSummary { split: string; n_cases: number; layers: string; table: Record<string, Record<string, Metric & { fooled?: number }>> }
export interface EvalBundle { dev?: RunSummary; holdout?: RunSummary; re3?: RunSummary; noise_dev?: NoiseSummary; noise_holdout?: NoiseSummary; dev_ab?: { layers: string; all: Metric; restricted: Metric }[] }
