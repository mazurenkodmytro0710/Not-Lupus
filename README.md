# Not Lupus

**The obvious suspect is not always the culprit. Investigate. Prove. Diagnose.**

Not Lupus finds the hidden root cause of a microservice incident. It writes down the obvious suspect
first (the service with the highest CPU), then tries to prove it wrong. Every service is compared with
its own normal behaviour, logs can support a suspicion but cannot accuse on their own, and request traces
show where a slowdown starts. The verdict comes with a deterministic confidence and an evidence chain
where every claim points to a real measurement. No language model makes any decision.

Built for **TelIT Hackathon 2026, Challenge #2 "Dr. House"** by team 322. Data: RCAEval RE2 and RE3
(public research benchmark, Pham et al., WWW 2025).

![Simple view: one incident as a plain-English story](docs/img/simple-investigation.jpeg)

The UI has two modes: **Simple** (default, plain English) and **Expert** (every evidence id, the
dependency graph, the timeline, all result tables).

---

## Contents
- [Quick start (offline, 2 minutes)](#quick-start-offline-2-minutes)
- [Full setup with the datasets](#full-setup-with-the-datasets)
- [Results](#results)
- [Limitations](#limitations)
- [Commands](#commands)
- [Dataset and protocol](#dataset-and-protocol)
- [How it works](#how-it-works)
- [Repository layout](#repository-layout)
- [Documents](#documents)

---

## Quick start (offline, 2 minutes)

Requirements: **Python 3.11** (the setup script installs it with `uv` when it is missing), **Node 20+**, Git.
No API key is needed.

```bash
git clone https://github.com/mazurenkodmytro0710/Not-Lupus
cd Not-Lupus
python tasks.py setup     # .venv, Python packages, npm packages
python tasks.py demo      # builds the UI and serves UI + API at http://127.0.0.1:8000
```

Without the dataset the UI still works. It shows five prepared incidents from `web/public/demo/` and the
badge reads **`OFFLINE · precomputed`**.

## Full setup with the datasets

The full system investigates every RE2 case live (badge **`LIVE ENGINE`**). Disk space needed: about 3.1 GB.

**1. RE2 (270 cases, about 2.8 GB)**
```bash
python tasks.py data
```
The download resumes from its cache if it is interrupted, so run the same command again after a network
error. Check the result:
```bash
ls data | grep -c '^re2'      # must print 270
```

**2. RE3 (90 cases, about 0.3 GB, only for the out-of-distribution evaluation)**
```bash
python -c "from huggingface_hub import snapshot_download as s; s('phamquiluan/RCAEval', repo_type='dataset', local_dir='data', allow_patterns=['re3*/*'])"
ls data | grep -c '^re3'      # must print 90
```

**3. Run the demo with live data**
```bash
python tasks.py demo          # open http://127.0.0.1:8000 and check that the badge says LIVE ENGINE
```

Tips:
- Hugging Face works without a token but is rate-limited. Set `HF_TOKEN` in your environment to speed up
  both downloads.
- `python tasks.py data` downloads the traces as well. For metrics and logs only, run
  `python scripts/download_re2.py --no-traces` instead (the call-graph rule needs traces).
- `data/` is in `.gitignore` and is never committed.

## Results

All numbers come from the committed files in `eval/results/`. They were reproduced from this repository
on 2026-11-29 (the dev-30 and RE3 runs match the committed JSON field by field; the holdout summary is
the committed run).

Top-1 means the true root-cause service is ranked first. Top-3 means it is among the first three.
MRR is the mean reciprocal rank of the true service.

**The engine was frozen before the test sets were run.** The SHA-256 hashes are in
`eval/FROZEN_NOTLUPUS.md`. The holdout (239 RE2 cases) was run once. RE3 was run afterwards with the
same frozen engine and no tuning.

### RE2 holdout: 239 incidents never used for tuning

"All services" means every service with metrics is a suspect and nothing is known in advance. This is
the headline setting.

| method | top-1 | top-3 | MRR |
|---|---|---|---|
| Obvious approach: highest mean CPU | 48.1 % | 74.9 % | 0.636 |
| N-Sigma (metric-only, see below) | 82.0 % | 92.9 % | 0.882 |
| BARO (metric-only, see below) | 31.8 % | 91.2 % | 0.616 |
| **Not Lupus** | **90.4 %** | **94.1 %** | **0.931** |

Restricted mode (only the 15 services that are ever a root cause in RE2) is shown for comparison only,
because that list is derived from the labels:

| method | top-1 | top-3 | MRR |
|---|---|---|---|
| Obvious approach | 55.2 % | 87.0 % | 0.725 |
| N-Sigma | 91.6 % | 99.2 % | 0.952 |
| BARO | 87.4 % | 98.7 % | 0.930 |
| **Not Lupus** | **93.7 %** | **98.7 %** | **0.964** |

**Anti-bias (holdout, 239 cases).** The obvious suspect was the right answer in 115 cases. Not Lupus kept
the obvious suspect 103 times and was correct all 103 times. It rejected the obvious suspect 136 times
and found the true cause in 113 of those cases.

**Fault type is an auxiliary hint only.** It is right 67.4 % of the time on holdout. The signature rule
was fitted on the 30 dev cases, where it scores 90.0 %, so it overfits. The UI labels it *AUXILIARY*.
The root-cause ranking does not depend on it.

### RE2 dev: 30 cases, used for tuning

| method | top-1 | top-3 | MRR |
|---|---|---|---|
| **Not Lupus, all services** | **90.0 %** | **96.7 %** | **0.931** |
| **Not Lupus, restricted** | **96.7 %** | 100.0 % | 0.983 |

### RE3: 90 incidents of a different kind (code-level faults f1–f5)

The engine was never designed or tuned on RE3. This is the out-of-distribution check.

| method (all services) | top-1 | top-3 | MRR |
|---|---|---|---|
| Obvious approach | 60.0 % | 70.0 % | 0.696 |
| N-Sigma | 67.8 % | 91.1 % | 0.793 |
| BARO | 15.6 % | 92.2 % | 0.529 |
| **Not Lupus** | **83.3 %** | **100.0 %** | **0.909** |

In restricted mode Not Lupus scores 66.7 % on RE3. In 21 of 90 cases the true service is not in the
label-derived list at all, which is why the headline uses *all services*.

### Robustness (holdout, all services, top-1)

The corruptions are symmetric (zero-mean) unless marked as false leads. "Severe" uses stronger settings
(for example 60 % missing cells, 3σ noise, 5 % spikes, 2-minute delays, a 4-minute start error).

| condition | Not Lupus top-1 |
|---|---|
| clean | 90.4 % |
| missing values (mild / severe) | 90.0 % / 90.0 % |
| noisy metrics (mild / severe) | 90.4 % / 91.2 % |
| outliers (mild / severe) | 90.4 % / 91.6 % |
| delayed telemetry (mild / severe) | 90.4 % / 90.4 % |
| incident start off by ±60 s / ±240 s | 92.5 % / 88.7 % |
| planted false lead, mild (decoy blamed 4.2 %) | 89.5 % |
| planted false lead, severe (decoy blamed 23.0 %) | 73.2 % |

## Limitations

- **A strong planted false lead still works 23 % of the time.** Under the severe fake clue (a 6-minute
  CPU burst at 20× plus 3,000 fake error lines on an innocent service), accuracy falls from 90.4 % to
  73.2 %. This is the one place where the system clearly degrades.
- **Fault type is only a hint.** It is 67.4 % on holdout and is not reported for RE3, whose fault taxonomy
  is different.
- **Sock Shop has no request traces** in the benchmark. The call-graph rule cannot run there, and on RE3
  Sock Shop accuracy is 66.7 %.
- **Restricted mode is not a fair prior.** Its service list is derived from the labels. We report it only
  for comparability.
- **BARO and N-Sigma are our own reimplementations** of the metric-only RCAEval baselines. They match the
  RCAEval code exactly on 8,620 metric columns, but the paper's multi-source variants are not reproduced,
  so the numbers are not directly comparable with the paper.
- **`inject_time` is given to the engine**, as in the RCAEval protocol. A start error of 4 minutes costs
  1.7 points (90.4 % → 88.7 %).
- **Known failure pattern:** a network delay on a caller can make the service it calls look guilty.
- Correlation is not causation. Onset order and trace slowdowns are evidence of propagation. The decision
  rests on each service's deviation from its own baseline plus where in the call graph the slowdown starts.

## Commands

| command | what it does |
|---|---|
| `python tasks.py setup` | `.venv` (Python 3.11 via `uv`), Python packages, npm packages |
| `python tasks.py data` | download RE2 (about 2.8 GB) into `data/` |
| `python tasks.py demo` | build the UI and serve UI + API at http://127.0.0.1:8000 |
| `python tasks.py dev` | API on :8000 and Vite dev server on :5173 with hot reload |
| `python tasks.py test` | pytest (101 tests) |
| `python tasks.py eval` | dev-30 accuracy (`eval/run_all.py --split dev`) |
| `python tasks.py eval-holdout` | 239 holdout cases (`--split holdout`) |
| `python eval/run_all.py --split re3` | RE3 evaluation (needs the RE3 download above) |
| `python tasks.py noise` | robustness table on dev |
| `python tasks.py export` | refresh the offline JSON used when no dataset is present |

`make` forwards to `tasks.py` on Linux and macOS. On Windows use `python tasks.py ...`.

### Reproducing the frozen results

```bash
git checkout v-final                  # the frozen engine
python tasks.py setup && python tasks.py data
python eval/run_all.py --split holdout
python eval/run_all.py --split re3
for f in src/engine/rank.py src/engine/investigate.py src/engine/fault_type.py src/engine/traces.py \
         src/engine/onset.py src/engine/features.py src/scoring.py src/evidence.py src/candidates.py; do
  git show HEAD:$f | sha256sum        # compare with eval/FROZEN_NOTLUPUS.md
done
```

## Dataset and protocol

- **RCAEval RE2** (Pham et al., *RCAEval: A Benchmark for Root Cause Analysis of Microservice Systems*,
  WWW 2025). Downloaded from Hugging Face `phamquiluan/RCAEval`. It is a public research benchmark; check
  the RCAEval repository for its terms. We use it only for research evaluation.
- **270 RE2 cases**: 3 systems (Online Boutique, Sock Shop, Train Ticket) × 5 root-cause services ×
  6 fault types (cpu, mem, disk, socket, delay, loss) × 3 runs. Metrics are sampled at 1 s. Logs are present
  for 269 cases, which form the evaluation set (dev-30 plus the 239-case holdout). Traces exist only for
  Online Boutique and Train Ticket.
- **RE3**: 90 cases, code-level faults f1–f5 on the same three systems.
- **`inject_time` is given** to the engine. The UI's Overview shows the same counts: 90 Online Boutique,
  90 Sock Shop and 89 Train Ticket incidents.
- **Ground truth is the RCAEval label** in the case directory name. The engine never sees it: features are
  computed from metrics, logs and traces only, the API exposes opaque case ids, and labels are read only
  by the evaluation scripts and by the UI's explicit *Reveal ground truth* button.

## How it works

1. **Evidence pack.** For each service, the relative change of each metric and of each log template
   (Drain3) after the incident start, compared with the service's own baseline before it.
2. **Obvious suspect.** The service with the highest mean CPU is saved as the first hypothesis, before the
   investigation starts, so the UI can show it being kept or overturned.
3. **Devil's advocate.** Each hypothesis is cross-examined: was it already high before the incident? Did it
   start deviating first? Is it only slow because a callee is slow (traces)? Did its own outgoing calls
   degrade?
4. **Re-ranking layers.**
   - **C, corroboration.** Log growth can at most double a service's metric signal. Logs corroborate but
     cannot accuse alone. This blocks log-only accusations, such as retry storms in callers.
   - **T, trace locus.** The deepest service whose incoming calls slowed while its own outgoing calls did
     not, together with its direct callees, bounds where the fault can be.
5. **Diagnosis.** The root cause, an auxiliary fault-type hint, a deterministic confidence (score separation
   plus the share of checks that agree), an evidence chain of ids, and a templated explanation. Every
   sentence cites evidence ids that exist (unit-tested).

## Repository layout

```
src/engine/        the engine: features, onset, traces, rank, fault type, noise handling, baselines
src/evidence.py    base evidence rule (frozen)     src/scoring.py  scoring (frozen)
src/api/           FastAPI: /api/cases, /api/investigate, /api/naive, /api/truth, /api/eval
web/               React + TypeScript + Vite + React Flow UI (Simple and Expert views)
eval/run_all.py    evaluation harness               eval/noise.py   robustness harness
eval/results/      committed result files (JSON)    eval/FROZEN_*.md  freeze hashes
scripts/           dataset download, demo export, baseline check against RCAEval
tests/             pytest suite (101 tests)
docs/              pitch, Devpost text, demo checklist, build log
```

## Documents

- `docs/DEVPOST.md`: project write-up for the submission
- `docs/PITCH.md`: pitch, demo script, backup plan and jury Q&A
- `docs/DEMO_CHECKLIST.md`: step-by-step demo run
- `docs/PROGRESS.md`: build log with every decision and the verification record
- `docs/PLAN.md`: design plan

## Credits

Dataset: RCAEval (Pham et al., WWW 2025), <https://github.com/phamquiluan/RCAEval>.
Team 322, TelIT Hackathon 2026.
