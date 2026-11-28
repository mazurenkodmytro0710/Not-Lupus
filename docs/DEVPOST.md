# Not Lupus — the obvious suspect is not always the culprit

*TelIT Hackathon 2026 · Challenge #2 "Dr. House" · branch `rostik/not-lupus`, tag `v-final`*

![Simple view: one incident told as a plain-English story](img/simple-investigation.jpeg)

## The problem
When an online shop slows down, the monitoring dashboard lights up everywhere at once. The quickest
explanation — "blame the service that looks the busiest" — is right only about half the time: on 239
incidents from the public RCAEval RE2 benchmark it finds the real cause in **48 %** of cases. The service
that *looks* worst is often a victim: it is slow because something it depends on broke.

## What Not Lupus does
It investigates like Dr. House: it writes down the obvious suspect first, then tries to prove itself wrong.
1. **What happened** — every service is compared with **its own normal behaviour** before the incident
   (metrics and log messages), not with the others. Busy is not the same as broken.
2. **The obvious suspect** — the busiest service is saved as the first hypothesis and cross-examined:
   was it already this busy before? did it go wrong first? did it only slow down waiting for someone else?
3. **The real cause** — two simple rules on top of the evidence: *logs can support a suspicion but cannot
   accuse on their own* (this is what defeats fake clues), and *request traces show where the slowdown
   starts* (callers are slow because of what they call).
4. **The verdict** — root cause, a confidence computed by a fixed formula, and an evidence chain
   ("Evidence 1 + Evidence 2 → Root cause"). Every sentence points to a real measurement. No language model
   makes any decision.

The UI has a **Simple view** for non-technical viewers (default) and an **Expert view** with every piece of
evidence, the dependency graph, the timeline and the full result tables.

## Results
All numbers come from `eval/results/*.json`. The engine was frozen (sha256 hashes in
`eval/FROZEN_NOTLUPUS.md`) **before** the 239 test incidents were run — once. RE3 was run afterwards with the
same frozen engine and no tuning. "All services" = every container is a suspect, no prior knowledge.

### RE2 holdout — 239 unseen incidents (3 systems × 6 fault types)
| top-1 / top-3 / MRR | all services | restricted (15 known root-cause services) |
|---|---|---|
| obvious approach (highest CPU) | 48.1 / 74.9 / 0.636 | 55.2 / 87.0 / 0.725 |
| N-Sigma (metric-only, our reimplementation) | 82.0 / 92.9 / 0.882 | 91.6 / 99.2 / 0.952 |
| BARO (metric-only, our reimplementation) | 31.8 / 91.2 / 0.616 | 87.4 / 98.7 / 0.930 |
| our first rule (evidence only) | 79.5 / 92.5 / 0.858 | 88.3 / 98.3 / 0.935 |
| **Not Lupus** | **90.4 / 94.1 / 0.931** | **93.7 / 98.7 / 0.964** |

Per system (all services, top-1): Online Boutique 93.8 %, Sock Shop 95.0 %, Train Ticket 82.3 %.
**Anti-bias:** Not Lupus kept the obvious suspect 103 times — correct all 103 times; it rejected it 136 times
and found the true cause 113 times.

### RE3 — 90 incidents of a different kind (code-level faults), never seen, no re-tuning
| top-1 / top-3 / MRR | all services |
|---|---|
| obvious approach (highest CPU) | 60.0 / 70.0 / 0.696 |
| N-Sigma (our reimplementation) | 67.8 / 91.1 / 0.793 |
| BARO (our reimplementation) | 15.6 / 92.2 / 0.529 |
| our first rule (evidence only) | 44.4 / 84.4 / 0.646 |
| **Not Lupus** | **83.3 / 100 / 0.909** |

The "logs cannot accuse alone" rule does most of the work here: 49 of the first rule's 50 RE3 misses blamed a
service only because its logs exploded. With the label-derived "restricted" list, Not Lupus scores only
66.7 % on RE3 — in 21 of 90 cases the true service is not on that list — which is why our headline uses
*all services*.

### Robustness — 239 holdout incidents, controlled corruption (top-1, all services)
| condition | our first rule | **Not Lupus** |
|---|---|---|
| clean | 79.5 % | **90.4 %** |
| 60 % missing values, 3σ noise, 5 % spikes, 2-min delays, no logs/traces | 78.2–90.0 % | **90.0–91.6 %** |
| incident start reported 4 minutes off | 69.0 % | **88.7 %** |
| planted fake clue (CPU burst + fake error logs) — decoy blamed | 39.3 % | **4.2 %** |
| severe fake clue (6 min, 20× CPU, 3,000 fake lines) — decoy blamed | 78.7 % | **23.0 %** |

## Honest limitations
- **A strong fake clue still works 23 % of the time.** Under the severe planted false lead, accuracy falls from
  90.4 % to 73.2 %. This is the one place where the system clearly degrades.
- **Fault type is only an auxiliary hint.** The rule that names the fault (CPU, memory, disk, network delay…)
  was fitted on 30 development incidents and is right only 67–69 % of the time on the 239 test incidents
  (90–93 % on the 30 it was fitted on — it overfits). The UI labels it "auxiliary"; the root-cause ranking
  does not depend on it.
- **BARO and N-Sigma are our own reimplementations** of the metric-only RCAEval baselines. We verified them
  against RCAEval's code (identical scores on 8,620 metric columns), but did not reimplement the paper's
  multi-source variants, so our numbers are not directly comparable with the paper's.
- **Sock Shop has no request traces** in the benchmark, so no call map can be drawn there and the trace rule
  is off; on RE3, Sock Shop accuracy is 66.7 %.
- `inject_time` (the incident start) is given to the engine, as in the RCAEval protocol. A 4-minute error
  costs 1.7 points.
- Known failure pattern: a network delay on a caller can make the service it calls look guilty.

## Run it — one command
```bash
python tasks.py setup    # Python 3.11 venv + dependencies + UI packages
python tasks.py demo     # build the UI, serve UI + API → http://127.0.0.1:8000
```
Works without downloading the dataset: the five prepared incidents run from saved results. With the data
(`python tasks.py data`, 2.8 GB) every one of the 269 RE2 incidents can be investigated live, and
`python tasks.py eval` / `python eval/run_all.py --split holdout|re3` reproduce the tables
(RE3 needs a separate 0.3 GB download — the exact command is in `docs/PROGRESS.md`, "Provenance").

## Screenshots (Simple view)
| | |
|---|---|
| ![Overview](img/simple-overview.jpeg) | ![Obvious answer vs Not Lupus](img/simple-compare.jpeg) |
| Overview: 9 of 10 vs 5 of 10, from the test results | The obvious answer ✗ next to Not Lupus ✓ |

## Built with
Python 3.11 · pandas / NumPy · Drain3 (log templates) · FastAPI · React 19 + TypeScript · Vite · React Flow ·
data: RCAEval RE2 and RE3 (public research benchmark, Pham et al., WWW 2025).
