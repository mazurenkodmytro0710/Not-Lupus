# Not Lupus (HouseOps) — branch `rostik/not-lupus`

Finds the hidden root cause of a microservice incident by testing the obvious suspect first,
cross-examining the alternatives with metrics, logs and traces, and rejecting what the evidence
does not support. TelIT Hackathon 2026, Challenge #2 "Dr. House". Data: RCAEval RE2.

> *The obvious suspect is not always the culprit. Investigate. Prove. Diagnose.*

![Simple view: one incident as a plain-English story](docs/img/simple-investigation.jpeg)

The UI has two modes: **Simple** (default, for non-technical viewers) and **Expert** (all evidence ids,
graph, tables). Demo flow: docs/DEMO_CHECKLIST.md. Project summary for judges: docs/DEVPOST.md.

## Results (from `eval/results/*.json`, produced by `eval/run_all.py`)

Holdout = 239 RE2 cases never used for tuning, evaluated **once** after the engine was frozen
(`eval/FROZEN_NOTLUPUS.md`). Top-1 = the true root-cause service is ranked first.

| candidates | method | top-1 | top-3 | MRR |
|---|---|---|---|---|
| all services (no prior) | naive: highest mean CPU | 48.1 % | 74.9 % | 0.636 |
| all services (no prior) | N-Sigma (metric-only) | 82.0 % | 92.9 % | 0.882 |
| all services (no prior) | BARO (metric-only) | 31.8 % | 91.2 % | 0.616 |
| all services (no prior) | evidence rule from `main` | 79.5 % | 92.5 % | 0.858 |
| all services (no prior) | **Not Lupus** | **90.4 %** | **94.1 %** | **0.931** |
| restricted (15 known RC services) | naive: highest mean CPU | 55.2 % | 87.0 % | 0.725 |
| restricted (15 known RC services) | N-Sigma (metric-only) | 91.6 % | 99.2 % | 0.952 |
| restricted (15 known RC services) | BARO (metric-only) | 87.4 % | 98.7 % | 0.930 |
| restricted (15 known RC services) | evidence rule from `main` | 88.3 % | 98.3 % | 0.935 |
| restricted (15 known RC services) | **Not Lupus** | **93.7 %** | **98.7 %** | **0.964** |

N-Sigma and BARO are the metric-only variants of the RCAEval baselines, reimplemented in
`src/engine/baselines.py` and **verified against RCAEval's own code** (`scripts/check_baselines_vs_rcaeval.py`:
identical scores on 8,620 columns). BARO's change-point step is skipped because `inject_time` is given.
The RCAEval paper reports multi-source variants, so its numbers are not directly comparable.
Why BARO is low with all services: idle databases with zero pre-incident disk spread (docs/PROGRESS.md).

### Out of distribution: RE3 (90 cases, code-level faults; engine frozen, no tuning)

| top-1 / top-3, all services | naive CPU | N-Sigma | BARO | rule from `main` | **Not Lupus** |
|---|---|---|---|---|---|
| RE3 | 60.0 / 70.0 | 67.8 / 91.1 | 15.6 / 92.2 | 44.4 / 84.4 | **83.3 / 100** |

Restricted mode on RE3: Not Lupus 66.7 % — in 21 of 90 cases the true service is not among the 15
RE2 root-cause services at all, which is why the restricted prior is not our headline.

### Other measurements
- Per fault / per system and anti-bias counts: UI dashboard and `eval/results/holdout.json`.
- **Fault type is an auxiliary signal only**: 67–69 % on holdout (the signature tree was fitted on 30
  dev cases, where it scores 90–93 % — it overfits). The root-cause ranking does not depend on it.
- Robustness on holdout (top-1, all services; `eval/results/noise_holdout.json`): clean 90.4 %; every symmetric
  corruption up to the severe level 90.0–91.6 %; incident start ±240 s 88.7 %; planted false lead 89.5 % (mild,
  decoy blamed 4.2 %) and **73.2 % (severe, decoy blamed 23.0 %)** — the only place where accuracy clearly drops.
  The rule from `main` under the same false leads: 56.1 % / 18.8 %.

## Run it

Requirements: Python 3.11 (`uv` installs it automatically), Node 20+.

```bash
python tasks.py setup          # .venv + pip deps + npm deps          (or: make setup)
python tasks.py data           # download RE2 (~2.8 GB) into data/    (optional for the demo)
python tasks.py eval           # accuracy table on dev-30 (eval-holdout: the 239 holdout cases)
python tasks.py demo           # build UI, serve UI + API at http://127.0.0.1:8000
```

**Without the dataset** the UI still works: it falls back to precomputed investigations of the
five demo cases in `web/public/demo/` (exported from the real API by `python tasks.py export`)
and shows an `OFFLINE · precomputed` badge. With the data the badge reads `LIVE ENGINE` and every
one of the 269 RE2 cases can be investigated, including Red Herring mode.

Other tasks: `test` (pytest), `noise` (robustness table), `dev` (API + Vite hot reload),
`export` (refresh offline JSON). Windows has no `make`; `tasks.py` is the portable runner.

## Dataset and protocol

- **RCAEval RE2** (Pham et al., *RCAEval: A Benchmark for Root Cause Analysis of Microservice
  Systems*, WWW 2025), public research benchmark, downloaded from Hugging Face
  `phamquiluan/RCAEval`; used here for non-commercial research/hackathon purposes. `data/` is
  never committed.
- 270 cases: 3 systems (Online Boutique, Sock Shop, Train Ticket) × 5 root-cause services ×
  6 fault types (cpu, mem, disk, socket, delay, loss) × 3 runs. Metrics (1 s), logs, and traces
  (OB and TT only — Sock Shop has no traces in RE2). 269 cases have logs and form the eval set:
  dev-30 (balanced, from `main`) + holdout-239.
- **`inject_time` is given to the engine**, as in the RCAEval protocol: RCA starts after anomaly
  detection, so the incident start is known. The noise experiments test what happens when it is
  off by ±60 s.
- **Ground truth** is the RCAEval label (encoded in the case directory name). The engine never
  sees it: features are computed from metrics/logs/traces only, the API exposes opaque case ids,
  and labels are read only by the evaluation scripts and by the UI's explicit "reveal" button.

### Why two candidate modes

- **all services**: every service that has metrics in the case is a candidate, including
  databases, Redis and the front-end. No prior knowledge. This is the honest headline.
- **restricted**: only the 15 services that are ever a root cause in RE2. This list is derived
  from the labels, so it is a prior that a real system would not have; `main` used it, and we
  report it for comparability. Both numbers are always shown side by side.

## How it works (short; details in docs/PLAN.md)

1. **Evidence pack** (frozen rule from `main`): per service, relative change of each metric and of
   each log template (Drain3) after vs before the incident start.
2. **Obvious suspect**: highest mean CPU — what a naive on-call engineer would blame. Saved before
   the investigation so the UI can show it being kept or overturned.
3. **Hypotheses + devil's advocate**: the obvious suspect and the top alternatives are each
   checked: deviation from *its own* baseline, "was it already high?", temporal onset, "is it the
   victim of a slower callee?" (traces), trace self-degradation.
4. **Re-ranking layers** (each A/B-tested on dev before adoption):
   - **C — corroboration**: log growth can at most double a service's metric signal; logs
     corroborate but cannot accuse alone (retry storms in callers, fake error bursts).
   - **T — trace locus**: the deepest service whose incoming calls slowed while its own outbound
     calls did not, plus its direct callees, bounds where the fault can be.
5. **Diagnosis**: root cause, an auxiliary fault-type hint (signature tree, see limits above), **deterministic** confidence
   (score separation + share of checks in favour), evidence chain of ids, templated explanation.
   No LLM decides anything.

Code map: `src/engine/` (new), `src/evidence.py`, `src/scoring.py` (frozen, from `main`),
`src/api/app.py` (FastAPI), `web/` (React + TypeScript + React Flow), `eval/run_all.py`,
`eval/noise.py`, `tests/`. Build log with every decision: `docs/PROGRESS.md`.
Pitch: `docs/PITCH.md`.
