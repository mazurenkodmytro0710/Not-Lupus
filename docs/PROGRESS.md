# PROGRESS — branch `rostik/not-lupus`

Autonomous build log. Newest step at the bottom. All numbers are copied from real script output.

## Step 0 — setup and reproduction (done)

- Branch `rostik/not-lupus` created from `main` (cb9d60d) and pushed. `main` is never touched.
- No Python 3.11 on the machine: installed `uv`, then `uv python install 3.11`, venv `.venv` (Python 3.11.18).
- RE2 downloaded from HF `phamquiluan/RCAEval` via `scripts/download_re2.py` (270 RE2 cases + `cases.parquet`,
  2.8 GB, traces for the 180 OB/TT cases; Sock Shop has no traces in the dataset).
- **main reproduces exactly**: `python -m src.eval_holdout` → cpu top-1 55.2 % / top-3 87.0 %, evidence
  top-1 **88.3 %** / top-3 **98.3 %** on 239 holdout cases; `eval/results_holdout.json` is byte-identical after
  the rerun (git diff empty). `python -m src.eval evidence` → 90.0 % / 100 % on dev-30.
- FROZEN.md hashes: the working-tree files differ only because git converts to CRLF on Windows
  (`core.autocrlf=true`); `git show HEAD:<file> | sha256sum` matches all three hashes. Frozen rule intact.
- Existing 13 tests pass.

## Step 1 — engine layers on top of the frozen rule (done)

Data facts checked before coding: metrics are 1 s resolution, 12 min before / 12 min after `inject_time`;
trace `duration` is microseconds, `statusCode` is always 0 in the cases inspected (so traces carry latency,
not errors); trace `serviceName` "frontendservice" == metric "frontend" (mapped by suffix rule); TT traces
do not include databases or `ts-ui-dashboard`, so e.g. `ts-auth-service` has no traced callers.

New code: `src/engine/{traces,onset,rank,fault_type,features,investigate}.py`, `eval/run_all.py`.
Frozen files (`src/evidence.py`, `src/scoring.py`, `src/candidates.py`) untouched — the evidence rule is the
base ranking; layers only reorder it.

Candidate modes (both always reported): `all` = every service with metrics (no prior);
`restricted` = the 15 RE2 root-cause services (label-derived prior, as in main).

### A/B on dev-30, attempt 1 (thresholds fixed a priori) — layers HURT

| layers | all top-1 | restricted top-1 |
|---|---|---|
| base (= frozen evidence rule) | 80.0 % | 90.0 % |
| V (victim demotion) | 76.7 % | 90.0 % |
| T (promote service with max trace self-degradation) | 76.7 % | 83.3 % |
| V+T | 73.3 % | 83.3 % |
| O (onset tie-break) | 80.0 % | 90.0 % |

Why it failed (looked at every flipped case):
1. V oscillated on mutual call edges (ts-seat ↔ ts-travel) — a bug.
2. T was conceptually wrong for network faults on leaf services: with delay/loss on productcatalog, its own
   server spans stay flat and the slowdown appears in the CALLER (recommendationservice), so "deepest slow
   service" points one hop too high.

### Fix (structural, no threshold changes)
- T now computes a **trace locus** = deepest self-degraded service S + its direct callees; the base leader is
  kept if it is inside the locus, otherwise the best-ranked locus member in base top-3 is promoted.
- V is a single pass and ignores mutual edges.

### A/B on dev-30, attempt 2

| layers | all top-1 / top-3 / MRR | restricted top-1 / top-3 / MRR |
|---|---|---|
| base | 80.0 / 93.3 / 0.854 | 90.0 / 100 / 0.950 |
| O | 80.0 / 93.3 / 0.854 | 90.0 / 100 / 0.950 |
| **T** | **86.7 / 93.3 / 0.899** | **93.3 / 100 / 0.967** |
| V | 80.0 / 93.3 / 0.858 | 90.0 / 100 / 0.950 |
| V+T | 86.7 / 93.3 / 0.897 | 93.3 / 100 / 0.967 |

**Decision: DEFAULT_LAYERS = T only.** V adds nothing over T and lowers MRR slightly; O is neutral.
V and onset are still computed and shown as devil's-advocate checks / timeline, they just do not reorder.
T fixed: checkout delay (all+restricted), route cpu (all), train loss (all), order mem (restricted).
Caveat: dev-30 has only 3–6 misses, so these A/B differences are a few cases; holdout decides.

### Fault type
- v1 ("largest relative change wins"): 53 % on dev — stress-ng memory/socket stressors also burn CPU.
- v2 priority tree (disk ≫ ; cpu-stress + mem / socket ; else network: loss if socket/mem/error growth, else
  delay), fitted on dev-30 signatures: **86.7 % (all) / 93.3 % (restricted)** on dev. Expect lower on holdout.

### Anti-bias on dev (restricted, notlupus): obvious suspect (max mean CPU) right in 17/30;
accepted 16 times (16 correct), rejected 14 times (13 correctly, 12 of those found the true cause).

Tests: `tests/test_engine.py` (23 tests: traces, locus/promote, victim, onset, fault type, investigation
evidence-id integrity, confidence). Full suite 36 passed.
