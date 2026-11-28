# Not Lupus — plan and architecture (branch `rostik/not-lupus`)

## Goal
Find the root-cause service of a microservice incident on RCAEval RE2 and *show the reasoning*:
obvious suspect → hypotheses → evidence for/against → diagnosis, every claim citing real data.
Scoring weights of the challenge: accuracy 35 %, hypotheses & anti-bias 25 %, explainability 20 %,
prototype 20 %.

## Data actually available (verified, not assumed)
| source | OB | SS | TT | notes |
|---|---|---|---|---|
| metrics `<svc>_<metric>` (1 s) | ✔ | ✔ | ✔ | cpu, mem, diskio, socket, latency-50/90, error, workload (not all for every service) |
| logs (`container_name`, `message`) | ✔ | ✔ | ✔ | 1 case without logs is excluded |
| traces (span parent → child) | ✔ | ✘ | ✔ | duration µs; `statusCode` always 0 → latency only; TT traces miss DBs and `ts-ui-dashboard` |
| `inject_time` | ✔ | ✔ | ✔ | given to the engine (RCAEval protocol) |
| explicit dependency graph | ✘ | ✘ | ✘ | built from traces where they exist; **no graph for Sock Shop** |

## Architecture
```
data/ (RE2, not committed)
  └─ src/loader.py ── src/engine/features.py  (cached per case: evidence pack, mean CPU, onsets, trace edges)
                        ├─ src/evidence.py + src/scoring.py   frozen evidence rule from main (base ranking)
                        ├─ src/engine/onset.py                when each service left its baseline
                        └─ src/engine/traces.py               caller→callee edges, before/after p50/p90
     src/engine/rank.py         re-ranking layers C (corroboration) and T (trace locus); V, O kept as checks
     src/engine/fault_type.py   signature tree → cpu / mem / disk / socket / delay / loss
     src/engine/investigate.py  obvious suspect, hypotheses, devil's-advocate checks, confidence,
                                evidence items with ids, explanation, graph, timeline (JSON)
     src/engine/baselines.py    N-Sigma, BARO RobustScorer (reimplemented)
     src/engine/noise.py        controlled corruptions (missing, noise, outliers, delay, jitter, red herring)
eval/run_all.py  eval/noise.py  → eval/results/*.json  (the only source of numbers in UI and docs)
src/api/app.py (FastAPI)  → web/ (React + TS + React Flow), offline fallback web/public/demo/*.json
```

## Decisions (why)
1. **Keep main's evidence rule as the base**, add layers that only reorder it, each A/B-tested on
   dev-30 and adopted only if it does not hurt (log in PROGRESS.md). Final: C + T.
2. **Two candidate modes**, always both: "all services" (no prior, the honest headline) and
   "restricted" (label-derived prior used by main, for comparability).
3. **No LLM in the decision path.** Confidence = 0.5·score separation + 0.5·share of decisive
   checks in favour — deterministic and explainable. (An LLM paraphrase layer was P2 and not built.)
4. **Ground truth is isolated**: opaque case ids in the API, label only via `/api/truth` after the
   diagnosis, used otherwise only by eval scripts.
5. **Holdout is run once** after freezing the engine (`eval/FROZEN_NOTLUPUS.md`).

## Status
P0 engine + eval ✔ · P1 hypotheses, evidence chain, graph, timeline, baseline comparison ✔ ·
P2 red herring ✔, noise robustness ✔, NSigma/BARO ✔, LLM paraphrase ✘ (not needed; deterministic
templates). Details and numbers: `docs/PROGRESS.md`. Pitch: `docs/PITCH.md`.
