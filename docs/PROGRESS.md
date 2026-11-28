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

## Step 2 — run_all.py (done)
`python eval/run_all.py --split dev|holdout [--ab]` → one table: top-1 / top-3 / MRR for every method, both
candidate modes, per fault and per system, plus fault-type accuracy and anti-bias counts. Writes
`eval/results/<split>.json`. Features are cached in `data/cache/` (gitignored).

## Step 3 — noise harness (done)
`eval/noise.py` with `src/engine/noise.py`: missing_values (20 % cells NaN), missing_sources (no logs, no
traces), noisy_metrics (+0.5σ gaussian), outliers (0.5 % cells ×10), delayed_telemetry (30 % of services
shifted 30 s), inject_jitter (±60 s), red_herring (decoy ≠ truth gets a 120 s CPU burst at 5×p95 + 300 fake
"ERROR … connection refused" lines). Seeded per case×condition.

First run (engine = T only) revealed two things:
1. Mild metric corruption changes nothing (verified the corruption IS applied: e.g. checkout latency-90
   rel change 18.16 → 18.05 … 18.66 — window means barely move). So the honest claim is "robust to MILD
   corruption"; no extreme-severity sweep was run.
2. **Dropping logs improved the base rule** (all-mode 80 → 90 %) and red herring fooled it 30 % of the time:
   logs are the false-lead channel (retry storms in callers, fake error bursts).

### New layer C (corroboration), decided before testing
`score = max(metric, min(log, 2 × metric))` — logs corroborate, cannot accuse alone.
Dev A/B (16 combinations, `eval/results/dev_ab.json`): C alone 90.0 / 96.7 (all), C+T 90.0 / 96.7 (all) and
**96.7 / 100 (restricted)** — best. **DEFAULT_LAYERS = C+T.**

Dev robustness with C+T (top-1, all services): clean 90.0 %; every mild corruption 90.0 %; red herring:
base rule 66.7 % (fooled 30 %), **Not Lupus 86.7 % (fooled 6.7 %)**. Restricted: 96.7 % clean, 90.0 % under
red herring (fooled 6.7 % vs 30 %).

## Step 4 — API (done)
`src/api/app.py`: `/api/health`, `/api/cases`, `/api/investigate/{id}?mode=&red_herring=`,
`/api/naive/{id}`, `/api/truth/{id}`, `/api/eval`. Case ids are **opaque** (`ob-638ba9`) because RE2 directory
names contain the label; truth only via `/api/truth` (UI "Reveal" button). NaN-safe JSON. Fixed: Windows
`read_text()` defaulted to cp1252 (em-dash mojibake) → all JSON I/O is utf-8 now.

## Step 5 — UI (done)
Vite + React 19 + TypeScript + @xyflow/react v13 (checked its exports: no `colorMode` prop, dark via CSS).
Dashboard (numbers from /api/eval), Investigation Workspace (6-stage replay of the real engine output,
hypothesis board with devil's-advocate checks, React Flow dependency graph, onset timeline, evidence panel
with clickable ids, final diagnosis with "A + B + C → cause" chain, deterministic confidence formula,
ground-truth reveal), Red Herring mode, Naive vs Not Lupus page. Offline fallback: `web/public/demo/*.json`
exported from the real API (`python tasks.py export`); badge shows LIVE ENGINE vs OFFLINE.

Smoke test: the Chrome extension could not inject into any page (even a plain JSON page) → switched to the
Chrome DevTools MCP browser. Dashboard + all 5 demo cases render, Red Herring (decoy checkoutservice) →
"diagnosis unchanged: emailservice", Reveal → "✔ Correct", Compare → naive currencyservice vs emailservice.
Console: one warning (I had hidden React Flow's attribution; restored it per their license) → 0 warnings.

## Step 6 — demo cases (done) — `eval/demo_cases.json`
Picked on dev (naive wrong / Not Lupus right / traces + logs), plus one honest "obvious suspect IS guilty":
1. OB `re2ob_emailservice_mem_2` — CPU blames currencyservice; traces frontend → checkout → email.
2. TT `re2tt_ts-route-service_delay_2` — 68 services; layer C caps a log storm in ts-order-other-service.
3. OB `re2ob_productcatalogservice_delay_2` — network delay on a leaf service.
4. TT `re2tt_ts-train-service_disk_3` — obvious suspect accepted (correctly).
5. SS `re2ss_user_cpu_1` — no traces; metrics + logs only, no graph drawn.
Known dev miss kept visible: OB checkout delay_2 → emailservice (callee inside the trace locus).

## Holdout — single run (engine frozen at 1c245aa, `eval/FROZEN_NOTLUPUS.md`)
| top-1 / top-3 / MRR | all services | restricted |
|---|---|---|
| naive max CPU | 48.1 / 74.9 / 0.636 | 55.2 / 87.0 / 0.725 |
| N-Sigma (reimpl.) | 74.5 / 90.8 / 0.834 | 90.8 / 99.2 / 0.948 |
| BARO RobustScorer (reimpl.) | 23.0 / 84.1 / 0.531 | 82.0 / 98.7 / 0.902 |
| evidence rule (main) | 79.5 / 92.5 / 0.858 | 88.3 / 98.3 / 0.935 |
| **Not Lupus (C+T)** | **90.4 / 94.1 / 0.931** | **93.7 / 98.7 / 0.964** |

- main's rule reproduces exactly inside run_all (88.3 / 98.3) → consistent harness.
- Requirement "holdout not worse than 88 %": met (93.7 % restricted, 90.4 % even without the prior).
- Per system top-1 (all): OB 94 %, SS 95 %, TT 82 %. Per fault (all): cpu 100, delay 88, disk 95, loss 85,
  mem 78, socket 98 %.
- Fault type: **67.4 % (all) / 68.6 % (restricted)** vs 90 / 93 % on dev → the signature tree overfit dev.
- Anti-bias (all): obvious suspect right in 115/239; Not Lupus kept it 103× (103 correct), overturned it
  136× (124 correctly, true cause found 113×).
- Misses (all, 23): TT mem 7, TT loss 5, SS delay 3, OB delay 2, OB mem 2, others 4.
- Baselines were added AFTER the holdout run (P2); the re-run left Not Lupus/evidence/cpu numbers
  byte-identical (checked). Note: N-Sigma restricted (90.8 %) beats main's rule; Not Lupus still leads.
  BARO all-services is weak because IQR = 0 on count metrics turns tiny changes into huge robust z.

## Step 7 — P2
- Done: NSigma + BARO (reimplemented from the papers, marked as such), Red Herring mode, noise robustness.
- Not done: LLM paraphrase of the explanation (deterministic templates already cite evidence ids;
  skipped to keep the demo dependency-free). `src/house_agent.py` from main is untouched and still usable.

## Verification before freeze
- `pytest`: 58 passed; coverage of new code (`src/engine`, `src/api`) **93 %**.
- **Clean run from scratch** in a fresh clone of the pushed branch (scratchpad), fresh venv:
  `python tasks.py setup` → Python 3.11.18 (first attempt got the machine's Python 3.14 because `uv` was
  only installed as a module → fixed `tasks.py` to find `python -m uv`), `python tasks.py test` (58 passed),
  `python tasks.py eval` with **no feature cache** (cold) → dev summary **identical** to the committed one,
  `python tasks.py demo` → UI + API on :8000, LIVE ENGINE, dashboard with holdout block, demo cases render,
  0 console messages. RE2 case folders were linked (junctions) instead of re-downloading 2.8 GB.
- Offline mode (API stopped): OFFLINE badge, 5 demo cases, Red Herring from precomputed files works.
- **Not done:** `eval/noise.py --split holdout` was killed by the OS-level memory guard after ~1 h and not
  restarted (instruction from the harness: do not restart memory-killed jobs unattended). Robustness numbers
  are dev-30 only. To run it later: `python eval/noise.py --split holdout --workers 2` (fewer workers = less RAM).
  The Vite dev server was killed the same way (irrelevant: `tasks.py demo` serves the built UI).

# FINAL SUMMARY (tag `v-demo`)

**Numbers (holdout, 239 unseen cases, single run after freezing):**
- top-1 all services (no prior): **Not Lupus 90.4 %** vs main's rule 79.5 %, N-Sigma 74.5 %, naive CPU 48.1 %,
  BARO 23.0 %. Top-3 94.1 %, MRR 0.931.
- top-1 restricted (label prior, like main): **93.7 %** vs main 88.3 %, N-Sigma 90.8 %, BARO 82.0 %, naive 55.2 %.
  Top-3 98.7 %, MRR 0.964. → requirement "not worse than 88 %" met.
- Anti-bias (all): kept the obvious suspect 103× — always correctly; overturned it 136× and found the true
  cause 113×.
- Fault type: 67–69 % (dev 90–93 % — overfit, said openly).
- Robustness (dev-30): mild corruptions → no change; red herring → fooled 6.7 % vs 30 % for main's rule.

**What works:** engine (evidence rule + layers C, T; hypotheses with devil's-advocate checks, deterministic
confidence, evidence ids, explanation), `eval/run_all.py`, `eval/noise.py`, FastAPI, React UI (dashboard,
workspace with replay, hypothesis board, React Flow graph, timeline, evidence panel, final diagnosis chain,
ground-truth reveal, Red Herring mode, Naive vs Not Lupus), offline fallback, 58 tests, one-command run.

**Not done:** LLM paraphrase (P2, deliberately skipped); holdout robustness run (memory); severity sweep of
the corruptions; RCAEval package baselines (ours are reimplementations); RE1/RE3 generalisation.

**Run the demo:** `python tasks.py setup` → (optional `python tasks.py data`) → `python tasks.py demo` →
http://127.0.0.1:8000. Without data: offline badge, 5 prepared cases. Script: docs/PITCH.md.

**Pitch risks:** (1) "restricted" uses a label-derived prior → lead with the all-services number;
(2) fault-type accuracy is mediocre on holdout → don't oversell it; (3) robustness only on dev and only mild
corruption → say so; (4) one known failure pattern: network delay on a caller makes its callee look guilty
(dev checkout delay_2); (5) Chrome extension could not drive the browser on this machine — screenshots were
taken with the DevTools browser; rehearse the live demo on the presenting laptop.

---
# Session 2 (after v-demo)

## Merge with main (done)
`git merge --no-ff origin/main` (76f2eb3: 7 teammate commits — rule v3 in `src/evidence_v3.py`, RE3
pre-registration and results, agent leak fix, offline demo in `demo/`, English docs). No rebase, no force.
Only `.gitignore` was touched on both sides and auto-merged (`data/` → `/data/`). My frozen engine files and
main's frozen rule files are untouched (hashes re-checked). Tests after merge: **97 passed** (58 mine + 39 theirs).

## BARO / N-Sigma check against the RCAEval code (done)
Read `RCAEval/e2e/baro.py`, `RCAEval/e2e/__init__.py::nsigma`, `RCAEval/io/time_series.py::preprocess`.
My v1 reimplementation had real bugs:
1. **|z| instead of signed z** — RCAEval takes `max(zscores)`, so only increases count; mine also rewarded drops.
2. **No per-window `drop_constant`** — RCAEval drops columns constant in the normal or anomalous window.
3. **Zero-spread rule** — sklearn replaces a numerically-zero scale (not only exactly 0) by 1.
4. **Memory bytes → MB** — not scale-invariant exactly when the scale was replaced by 1.
After the fixes `scripts/check_baselines_vs_rcaeval.py` (RCAEval logic copied verbatim, sklearn scalers) on
dev-30: 8,620 columns, **max score difference 0**, identical top-5 column order **60/60**. One deliberate
difference: RCAEval uses Python's built-in `max()`, which returns NaN when the first anomalous sample is NaN
(8 columns on dev); we use `nanmax`.

Holdout top-1 after the fix (all / restricted): N-Sigma 74.5 → **82.0** / 90.8 → **91.6**;
BARO 23.0 → **31.8** / 82.0 → **87.4**. Not Lupus, main's rule and naive CPU byte-identical (re-checked).

**Why BARO (metric-only) is still low with all services:** 135 of its 163 misses blame `redis` (OB) or
`session-db` (SS); in all inspected misses the winning column is a `diskio` series whose pre-incident IQR is
exactly 0 (idle disk with rare writes) → RobustScaler sets the spread to 1 → the "z-score" is a raw byte
difference. The restricted mode excludes those containers (87.4 %). This is a property of the reference
algorithm on an all-containers candidate set, not of our code. The RCAEval paper evaluates multi-source
`mmbaro` (15 s resampling + log/trace series) — not reimplemented here, so our numbers are not comparable to
the paper's. Labelled in UI/PITCH as "metric-only, verified against RCAEval code", kept off the main slide.

## Robustness: severity levels and a fast, resumable harness (done on dev; holdout running)
- `src/engine/noise.py`: `Level` dataclass; MILD = session-1 parameters; **SEVERE fixed before any severe run**:
  60 % cells missing, 3σ noise, 5 % cells ×10 spikes, 60 % of services 120 s late, start time ±240 s,
  red herring 360 s at 20× p95 CPU + 3,000 fake error lines. `missing_sources` has no severity.
- `src/engine/refeature.py`: metric-only corruptions recompute only metric deltas / mean CPU / onsets and reuse
  cached Drain3 log and trace features (unit test: equal to the full computation); red herring re-mines logs for
  the decoy only; `inject_jitter` is fully recomputed. `eval/noise.py`: in-process with `--workers 1`, JSONL
  checkpoint (`eval/results/noise_<split>.jsonl`), resume, `--conditions` subsets, `--aggregate-only`.
- Validation: every MILD dev number is **identical** to session 1 (computed the slow way then).
- Dev (30), top-1 all services — clean 90.0 %. Severe symmetric corruption: missing 93.3, noise 96.7,
  outliers 93.3, delayed 90.0, jitter ±240 s 93.3 → **no drop**. Severe red herring: **Not Lupus 73.3 %
  (fooled 26.7 %)**, main's rule 33.3 % (fooled 66.7 %), naive 33.3 % (fooled 36.7 %).
- Where accuracy starts to fall: only under ASYMMETRIC false signals. Symmetric, zero-mean or
  window-proportional corruption cancels in "relative change of 12-min window means" — that is the honest
  reason, not magic robustness. Small increases under severe noise (90 → 96.7 %) are noise in 30 cases.

## RE3 out-of-distribution (done) — `eval/results/re3.json`
Frozen engine, no tuning, 90 cases (code-level faults f1–f5, same 3 systems; teammate's `eval/cases_re3.json`).
| top-1 / top-3 / MRR | all services | restricted |
|---|---|---|
| naive CPU | 60.0 / 70.0 / 0.696 | 60.0 / 60.0 / 0.639 |
| N-Sigma | 67.8 / 91.1 / 0.793 | 61.1 / 74.4 / 0.679 |
| BARO | 15.6 / 92.2 / 0.529 | 64.4 / 74.4 / 0.697 |
| main's rule | 44.4 / 84.4 / 0.646 | 55.6 / 76.7 / 0.654 |
| **Not Lupus** | **83.3 / 100 / 0.909** | 66.7 / 76.7 / 0.717 |
- main's rule all-services 44.4 % = the teammate's pre-registered RE3 result for v2 (a) → harness consistent.
- Restricted is broken by construction on RE3: true service not a candidate in **21/90** cases.
- Per system (all): OB 90 %, SS 67 % (no traces), TT 93 %. Fault-type accuracy n/a (different taxonomy).
- Why it generalises — ablation on RE3 (analysis only, nothing changed): base 44.4 % → **C alone 81.1 %** →
  C+T 83.3 %. 49 of the base rule's 50 RE3 misses accuse a service on log growth alone (code faults create
  log storms in callers). T: +2.2 pts all-services but −3.3 pts restricted on RE3.
- Anti-bias on RE3 (all): kept the obvious suspect 42× (42 correct); overturned it 48× (true cause found 33×).

## Fault type → auxiliary (done)
UI: "likely fault type · AUXILIARY · 67–69 % on holdout" tag with tooltip, removed from the evidence-chain
"cause" box, dashboard tile dashed and labelled "auxiliary; rule fitted on dev, overfits". PITCH/README updated.

## Holdout robustness (done) — `eval/results/noise_holdout.json`
The first unattended attempt (background, `--workers 1`) was killed again by the OS memory guard after 433 of
3,346 tasks (free RAM ~1 GB of 7.7 GB; the rest is used by other apps on this machine, not by leftovers of mine).
Then, per the instruction "run per noise type and merge": `--max-tasks` + `scripts/noise_chunks.sh` (checks free
RAM before each chunk, stops below 0.8 GB), run in the FOREGROUND in chunks of 60–400 tasks, resuming from the
JSONL checkpoint. Free RAM stayed 1.0–1.3 GB; all 3,346 tasks finished. Slowest part: inject_jitter on Train
Ticket (full Drain3 + trace recompute, ~30 s per case).

| top-1, all services | naive | main's rule | **Not Lupus** |
|---|---|---|---|
| clean | 48.1 | 79.5 | **90.4** |
| missing values 20 % / 60 % | 47.7 / 47.7 | 79.5 / 79.5 | **90.0 / 90.0** |
| logs + traces lost | 48.1 | 90.0 | **90.0** |
| noise 0.5σ / 3σ | 48.1 / 48.1 | 79.5 / 81.2 | **90.4 / 91.2** |
| spikes 0.5 % / 5 % | 47.7 / 47.7 | 79.5 / 80.8 | **90.4 / 91.6** |
| delayed 30 s / 120 s | 47.7 / 47.7 | 79.1 / 78.2 | **90.4 / 90.4** |
| start time ±60 s / ±240 s | 48.1 / 48.1 | 80.3 / **69.0** | **92.5 / 88.7** |
| red herring mild (decoy blamed) | 46.4 (14.2) | 56.1 (39.3) | **89.5 (4.2)** |
| red herring severe (decoy blamed) | 27.6 (41.0) | 18.8 (78.7) | **73.2 (23.0)** |
Restricted mode follows the same pattern (93.7 clean; 92.5 / 74.1 under mild / severe red herring).
**Where accuracy starts to fall:** only under a strong asymmetric false lead (−17 pts) and slightly under a
4-minute start-time error (−1.7 pts). Note that "logs + traces lost" helps main's rule (79.5 → 90.0): its
false leads come from logs — the same effect layer C removes.

## Clean run from scratch, session 2 (done)
Fresh clone of the pushed branch (295c874) in the scratchpad (`fresh2`; the old clone with junctions was left
alone so nothing could be deleted through a junction): `python tasks.py setup` → Python 3.11.18, exit 0;
`test` → **100 passed**; `eval` (cold, no feature cache, RE2 + RE3 folders linked) → dev summary identical to the
committed one except a newly added field (`gt_not_in_candidates`; all numbers equal) → committed dev.json
replaced with the fresh output; `demo` → LIVE ENGINE, dashboard shows holdout / RE3 / dev / robustness blocks,
three demo investigations computed cold, AUXILIARY fault-type tag present, 0 console messages.
`eval/run_all.py` default workers lowered 6 → 2 (this 7.7 GB machine kills big process pools).

# FINAL SUMMARY, session 2 (tag `v-demo-2`)

**Accuracy (top-1, all services = no prior; frozen engine):**
- RE2 holdout (239): **Not Lupus 90.4 %** vs naive 48.1 %, N-Sigma 82.0 %, main's rule 79.5 %, BARO 31.8 %.
  Restricted: 93.7 % (N-Sigma 91.6, main 88.3, BARO 87.4, naive 55.2).
- RE3 out-of-distribution (90, code-level faults, never seen): **Not Lupus 83.3 % (top-3 100 %)** vs naive 60.0,
  N-Sigma 67.8, main's rule 44.4, BARO 15.6. Drop vs RE2 explained (different fault family; Sock Shop without
  traces 67 %); layer C carries the generalisation (49/50 base misses were log-only accusations).
- Anti-bias (holdout): kept the obvious suspect 103× → 103 correct; overturned it 136× → true cause 113×.
- Robustness (holdout): symmetric corruption up to the severe level 90.0–91.6 %; start time ±240 s 88.7 %;
  red herring mild 89.5 % (decoy blamed 4.2 % vs 39.3 % for main's rule), severe **73.2 %** (23.0 % vs 78.7 %) —
  the only clear drop.
- Fault type: auxiliary only (67–69 % holdout), labelled as such in UI/PITCH/README.

**Done this session:** merge with main (no conflicts beyond .gitignore, 100 tests), BARO/N-Sigma verified
against RCAEval code (bugs fixed; 0 score difference on 8,620 columns), severe noise level + fast resumable
harness, holdout robustness complete, RE3 table in eval/Dashboard/PITCH, fault type demoted to auxiliary,
PITCH v2 (headline 90.4 vs 48.1, anti-bias slide, red herring slide, RE3 slide, screenshot backup plan),
4 backup screenshots in docs/img/, clean run from scratch.

**Not done / caveats:** multi-source BARO (`mmbaro`) not reimplemented; RE1 not used (teammate reserved it for
tuning); no LLM paraphrase; robustness on RE3 not measured; the two holdout-robustness background attempts
were killed by the OS memory guard — the final table was produced in guarded foreground chunks (same code,
same seeds, checkpoint in `eval/results/noise_holdout.jsonl`).

**Run the demo:** `python tasks.py setup` → `python tasks.py demo` → http://127.0.0.1:8000 (works without the
dataset: offline bundle). Backup: `docs/img/{dashboard,investigation,herring,compare}.jpeg`, order in PITCH.

**Pitch risks:** lead with all-services numbers (restricted prior is label-derived and breaks on RE3);
BARO is metric-only — do not compare with the paper; fault type is auxiliary; severe red herring still
fools us 23 % of the time — say it; rehearse on the presenting laptop (this machine has 7.7 GB RAM and the
Chrome extension could not drive the browser here).

---
# Session 3 — UI for non-technical viewers (tag `v-final-ui`)

Engine and eval untouched (hashes of `src/scoring.py`, `src/evidence.py`, `src/engine/*` unchanged; `git diff`
empty for them). Changes: `web/` and one ADDED API field.

## API: new field `simple` on /api/investigate (added only, nothing removed or renamed)
`src/api/simple.py`: every candidate with its frozen evidence score and a status (root / unusual / normal,
threshold 0.5 = the engine's own "deviating" threshold), incident start as a UTC clock time, and a chart
series: 3–4 services (root, obvious suspect, top of the ranking), each service's leading metric divided by
its own pre-incident median, 10 s buckets. Not used for the diagnosis. Test: `tests/test_api.py` checks
that root cause and ranking equal a direct `investigate()` call and that the series has no NaN. 101 tests pass.

## Web
- Header toggle **Simple / Expert**, Simple by default, remembered in localStorage. Expert = the previous UI,
  unchanged (all tabs, tables, graph, evidence ids, Red Herring).
- `web/src/simple/glossary.ts` — the single dictionary: service nicknames (carts-db → "shopping cart
  database", user → "user accounts", front-end → "website", Train Ticket services, *-mongo → "… database"),
  metric words, "×" formatting, High/Medium/Low from the deterministic confidence (≥ 0.8 / ≥ 0.6), status
  labels ("✓ Root cause" / "✗ Not the cause"), one-sentence "?" explanations.
- `web/src/simple/story.ts` — sentences built from the real investigation: "why" line, obvious-suspect story
  (multiples computed from scores; capped at "over 100×"), 2–4 clues with icons (📈 metric jump, 📄 log
  storm, ⏱ went wrong first, 🔗 slow at the source / others wait for it), "ruled out" lines.
- `SimpleView` — verdict card, Step 1 (n of N unusual + colour tiles + chart), Step 2 (obvious suspect, also
  the "this time it is right" variant), Step 3 (clues + chain "… + … → Root cause"); calm one-liner when
  there are no traces; **Replay** reveals 1 → 2 → 3 → verdict with a fade/rise animation (reduced-motion
  respected). `SimpleDashboard` — "Finds the real cause in 9 of 10 … obvious approach 5 of 10" + 3 cards, all
  from eval JSON. `SimpleCompare` — "Obvious answer" vs "Not Lupus", ✓/✗ after "Show the real answer".
- Palette: green normal, yellow unusual, red root cause, grey ruled out; no monospace in Simple view; fluid
  type (clamp) checked at 1366×768 (no horizontal overflow) and 1920×1080.

## Bugs found and fixed while checking
- Chart legend classes collided with Expert's `.lg-*` legend classes (whole items painted) → renamed `cl-*`.
- Root line clipped at the top and "incident start" label overlapping lines → headroom + label moved.
- "moved far more than 1,000× further" read as hyperbole → "changed over 100× more".
- Offline bundle: Vite copies `public/` at build time — exporting after the build left stale files; and the
  browser served a cached old JSON → rebuilt, and the client now fetches with `cache: 'no-cache'`
  (revalidates, cheap). Export got `--no-herring` (Expert herring files unchanged, not recomputed).

## Verification
- Live API: Simple view (investigation + compare) on all 5 demo incidents + 6 non-demo incidents (2 per
  system) = 22 views: no "undefined"/"NaN"/"null", no empty step, 2–4 clues, 4 chart lines, the no-traces line
  on Sock Shop, 0 console messages. Replay order verified (0 → step 1 → 2 → 3 → verdict).
- Offline (static files, API down): all 5 demo incidents + compare render; only the expected /api 404s.
- Expert regression: same tabs, all dashboard blocks, workspace renders.
- Screenshots: `docs/img/simple-overview.jpeg`, `simple-investigation.jpeg`, `simple-compare.jpeg`.
- Docs: `docs/DEMO_CHECKLIST.md` (new; demo in Simple view, Expert only for questions), PITCH demo + backup
  sections rewritten, README points to the Simple screenshot.

---
# Session 4 — final checks (tag `v-final`)

## Provenance: RE2 holdout and RE3 ran on the same, unchanged engine (verified)
- Engine frozen at commit **`1c245aa`** (`eval/FROZEN_NOTLUPUS.md`, sha256 of 9 files: engine `src/engine/
  {rank,investigate,fault_type,traces,onset,features}.py` + base rule `src/{scoring,evidence,candidates}.py`).
- `git diff 1c245aa HEAD -- <those files> src/loader.py` is **empty**; the last commit touching each of them
  is `1c245aa` or older. All 9 sha256 hashes of HEAD equal the frozen ones (re-checked at `84d5291`).
- Holdout results were written at `1facb4d` (first run) / `f0db629` (baseline fix), RE3 at `e7197ac` — all
  after the freeze, all with the identical engine. Later commits changed only the eval harness (new split,
  baselines, worker default), the API (added field) and the UI.
- **Re-run on the final code (`84d5291`)**: summaries identical and every per-case rank and prediction
  identical for both splits (holdout Not Lupus all-services top-1 0.904; RE3 0.833). The re-run files are
  the committed ones from now on (they only add the newer `gt_not_in_candidates` field).

Reproduce (needs `python tasks.py data` and RE3, ~0.3 GB):
```bash
git checkout v-final
python tasks.py setup
python tasks.py data                                   # RE2
python -c "from huggingface_hub import snapshot_download as s; s('phamquiluan/RCAEval', repo_type='dataset', local_dir='data', allow_patterns=['re3*/*'])"
python eval/run_all.py --split holdout                  # RE2 holdout, 239 cases
python eval/run_all.py --split re3                      # RE3, 90 cases (out of distribution)
for f in src/engine/rank.py src/engine/investigate.py src/engine/fault_type.py src/engine/traces.py \
         src/engine/onset.py src/engine/features.py src/scoring.py src/evidence.py src/candidates.py; do
  git show HEAD:$f | sha256sum; done                    # compare with eval/FROZEN_NOTLUPUS.md
```

## Clean run from scratch after the UI changes (done)
Fresh clone of `5d49fec` (scratchpad `fresh3`), new venv: `python tasks.py setup` → Python 3.11.18, exit 0;
`test` → **101 passed**; `eval` (dev, cold — no feature cache) and `run_all.py --split re3` (cold) → summaries
**identical** to the committed ones (dev 90.0 %, RE3 83.3 % all-services top-1). The holdout was re-run on the
final code earlier in this session (cached features) with identical per-case results; a cold 239-case holdout
run was skipped on this 7.7 GB machine (≈ 30 min of trace processing, risk of the OS memory guard).
`python tasks.py demo` → Simple view by default; Overview shows "9 of 10" vs "5 of 10" and cards
"113 of 136", "39% → 4%", "83%" (= eval files); all 5 prepared incidents render cold (root cause, High
confidence, 4 chart lines, 2–4 clues), no "undefined/NaN/null", 0 console messages.

# FINAL SUMMARY (tag `v-final`)

**Final numbers** (engine frozen at `1c245aa`, unchanged since; every number from `eval/results/*.json`):
| top-1, all services (no prior) | obvious (max CPU) | N-Sigma* | BARO* | first rule | **Not Lupus** |
|---|---|---|---|---|---|
| RE2 holdout, 239 unseen | 48.1 | 82.0 | 31.8 | 79.5 | **90.4** (top-3 94.1) |
| RE3, 90 never seen, other fault family | 60.0 | 67.8 | 15.6 | 44.4 | **83.3** (top-3 100) |
\* metric-only, our reimplementation, verified against RCAEval code. Restricted prior (holdout): 93.7 %.
Anti-bias (holdout): kept the obvious suspect 103× → 103 correct; rejected it 136× → true cause found 113×.
Robustness (holdout): symmetric corruption 90.0–91.6 %; start time ±4 min 88.7 %; fake clue blamed
4.2 % (mild) / 23.0 % (severe; accuracy 73.2 %). Fault type: auxiliary only, 67–69 %.

**Run the demo:** `python tasks.py setup` → `python tasks.py demo` → http://127.0.0.1:8000 (Simple view;
no dataset needed for the 5 prepared incidents). Script: `docs/DEMO_CHECKLIST.md`, `docs/PITCH.md`.
Write-up for judges: `docs/DEVPOST.md`.

**Risks:** (1) severe fake clue still fools it 23 % of the time — say it before being asked;
(2) lead with all-services numbers (restricted prior is label-derived and breaks on RE3: 21/90);
(3) fault type is auxiliary — never present it as a result; (4) BARO/N-Sigma are metric-only
reimplementations, not the paper's numbers; (5) Sock Shop has no traces → no call map there;
(6) presenting laptop: rehearse `setup` + `demo` on it; close other apps (memory).

**Plan B:** API down or no dataset → the UI switches to saved results automatically ("saved results" tag),
the 5 prepared incidents + Overview still work. UI does not start → screenshots in `docs/img/` in the order
`simple-overview` → `simple-investigation` → `simple-compare` (+ Expert `dashboard`, `investigation`,
`herring` for questions). No laptop at all → PITCH slides 1–4 carry the argument.
