# Pre-registration: independent check of the evidence rule on RE3

Written: 2026-11-28 15:41 CET, before downloading RE1/RE3 and before looking at any RE3
data or RE3 labels. Base commit 279dfb2. This file is not changed after results are seen.

## Evaluation set

- The **only** evaluation set is **RE3** (RCAEval, `phamquiluan/RCAEval`): every RE3 case
  folder that has `metrics.parquet`, saved to `eval/cases_re3.json`.
- RE3 has never been used in this project: no rule, threshold, prompt or code was
  designed or checked on it.
- **RE1 is reserved for tuning in a later step.** In this step it is only downloaded and
  label-checked (counts only). No RE1 case is run through any rule or baseline here, and
  no RE1 eval file is written.
- No RE2 case is run in this step.

## Methods

- **Main result: rule v3** (`eval/FROZEN_v3.md`: `src/evidence_v3.py`, `src/scoring.py`,
  `src/candidates.py`, `src/evidence.py`), unchanged.
- **Comparison only: rule v2** (`eval/FROZEN.md`), unchanged.
- **Context only: baseline "highest mean CPU"** (`src/baseline.py`) with the same
  candidate restriction.
- No agent run. No tuning of any rule, threshold or candidate logic.

## Candidate logic

Same as before: candidates = RE2 root-cause services from `data/cases.parquet`
(`src/candidates.py`) that appear in the case's metrics.
It counts as **broken** for RE3 if, for any RE3 case, the ground-truth service is not
among the candidates, or a case has fewer than 2 candidates. In that case the run stops
and this is reported; the candidate logic is not changed in this step.

## Success measures (reported as they come out, good or bad)

- Top-1 and top-3 accuracy of v3 on RE3: overall, per system, per fault type.
- The same for v2 and the CPU baseline, for comparison and context.
- Counts of `logs_unavailable` (v3): per service and per reason, and the number of cases
  affected.

## Stop conditions

- Less than 15 GB free disk space before downloading.
- Any label mismatch for RE3 between case folders and `cases.parquet` (system, service,
  fault, run, inject_time, has_logs, has_traces, n_metrics, n_timesteps).
- Broken candidate logic as defined above.

---

## Addendum 1 (2026-11-28 16:29 CET, before any rule was run on RE3)

**Why:** the pre-registered candidate check failed before any rule was run. In 21 of 90
RE3 cases the ground-truth service is not a candidate (`adservice` 9, `cartservice` 3,
`front-end` 9), because the candidate list is the set of RE2 root-cause services from
`cases.parquet`. That list is derived from RE2 labels, which was a mistake in how
candidates were chosen on RE2: it restricts the search to services already known to be
root causes. This deviation from the first version of this pre-registration follows
from that mistake. No RE3 result had been seen when this addendum was written; only the
labels (label check) and the metrics column names (candidate check) were read.

**(a) Main result.** Candidates on RE3 = all services of the case that have a `<service>_cpu`
column in `metrics.parquet`, with no labels involved (infrastructure containers such as
databases and caches included). Rules v3 (main) and v2 (comparison) and the CPU baseline
(highest mean CPU over all `_cpu` columns) are run on all 90 RE3 cases with these
candidates. Everything else (scoring, evidence, thresholds) is unchanged.

**(b) Secondary result.** The original candidate logic (`src/candidates.py`, RE2
root-cause services present in the metrics), evaluated only on the 69 RE3 cases where
the ground-truth service is among those candidates. The 21 excluded cases are listed
explicitly in the results. This subset is biased (it drops every case whose root cause
was never a root cause in RE2) and is reported as secondary only. Rules v3, v2 and the
restricted CPU baseline are run on it.

**Data notes, fixed before running:**
- Cases whose `metrics.parquet` mixes services of two systems (found: 3 cases, e.g.
  `re3ob_adservice_f3_2`) are flagged in the results, not fixed or excluded.
- Labels are taken from `cases.parquet` only. The identical `root_cause.txt` files in
  `re3ss_front-end_f2_1` and `re3ss_front-end_f2_2` are left as they are.

**Success measures** are unchanged: top-1 and top-3 overall, per system and per fault
type, for (a) and (b) separately, plus `logs_unavailable` counts (v3).
