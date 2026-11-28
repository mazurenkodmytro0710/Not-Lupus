# Not Lupus — pitch (3–5 min), demo script, backup plan, jury Q&A

Every number below is copied from `eval/results/*.json`. Holdout = 239 RE2 cases, run once after
the engine was frozen (`eval/FROZEN_NOTLUPUS.md`). RE3 = 90 out-of-distribution cases, frozen engine,
no tuning. Demo: `python tasks.py demo` → http://127.0.0.1:8000 (offline bundle if no dataset).

---

## Slide 1 — the headline (accuracy, 35 %)

# 90.4 % vs 48.1 %
**Top-1 root cause on 239 unseen incidents, every container a suspect (no prior knowledge).**
Not Lupus 90.4 % · naive "blame the busiest service" 48.1 %.

Small print on the slide: top-3 94.1 %, MRR 0.931. Our team's first rule: 79.5 %.

## Slide 2 — anti-bias: it can change its mind, and it knows when not to (25 %)

| | times | correct |
|---|---|---|
| kept the obvious suspect | 103 | **103** |
| overturned the obvious suspect | 136 | true cause found **113** |

"It is not contrarian: when the busiest service really is guilty, it says so — 103 out of 103."

## Slide 3 — red herring: a planted false lead (25 % + robustness)

A fake 2-minute CPU burst + 300 fake `ERROR connection refused` lines on an innocent service:

| how often the decoy is blamed | our first rule | **Not Lupus** |
|---|---|---|
| mild false lead, dev-30 | 30.0 % | **6.7 %** |
| mild false lead, holdout-239 | 39.3 % | **4.2 %** |
| severe false lead (6 min, 20× CPU, 3 000 lines), holdout-239 | 78.7 % | **23.0 %** |

Accuracy under the mild false lead (holdout): 56.1 % → **89.5 %**; under the severe one: 18.8 % → **73.2 %**.
Why: **logs may corroborate a metric signal but cannot accuse on their own** (layer C).
Everything else we tried barely moves it (holdout, all services, top-1, clean 90.4 %): 60 % missing cells
90.0 %, 3σ noise 91.2 %, 5 % spikes 91.6 %, 60 % of services 2 min late 90.4 %, no logs and no traces at all
90.0 %, incident start off by 4 minutes 88.7 % (our first rule: 69.0 %).

## Slide 4 — does it generalise? RE3, never seen (accuracy)

| top-1, 90 RE3 cases (code-level faults), all services | |
|---|---|
| naive "busiest service" | 60.0 % |
| N-Sigma (metric-only, verified vs RCAEval code) | 67.8 % |
| our first rule | 44.4 % |
| **Not Lupus (frozen, no tuning)** | **83.3 %** (top-3 100 %) |

Drop from 90.4 % → 83.3 %: RE3 faults are code-level (different fault family), and Sock Shop
(no traces) falls to 67 %. The ablation shows *why it still works*: 49 of 50 misses of the first rule
were log-only accusations, which layer C blocks (44.4 % → 81.1 % from that layer alone).

## Slide 5 — how it reasons (explainability 20 %, technical 20 %)
Evidence pack (each service vs **its own** baseline: metrics + Drain3 log templates) → obvious suspect
saved → devil's-advocate checks per hypothesis (already high before? started first? victim of a slower
callee? traces) → layers C (corroboration) + T (trace locus) → root cause + **deterministic** confidence
+ evidence chain of ids. No LLM decides. FastAPI + React, 100 tests, one-command run, offline fallback.

---

## Live demo (2–3 min) — in Simple view
The UI opens in **Simple view** (plain English, big type, one story per incident). Follow
docs/DEMO_CHECKLIST.md; switch to **Expert** only when a juror asks for detail.

1. **Overview**: "Finds the real cause in 9 of 10 incidents. The obvious approach: 5 of 10." (from the
   holdout results) + three cards: rejected the obvious suspect 136× — right 113× · fake clues 39 % → 4 % ·
   83 % on unseen data.
2. **"Boutique checkout is slow — CPU points at currency"** → *Replay the investigation*; steps appear one by one:
   - *What happened*: 3 of 12 services unusual (yellow), the cause in red; a chart shows the email sender
     shooting to hundreds of times its normal level exactly at the incident start.
   - *The obvious suspect — and why it's wrong*: "Most people would blame the currency converter: it uses the
     most CPU. But it was already this busy before the problem started — busy is not the same as broken."
   - *The real cause*: plain clues with icons (📈 metrics, ⏱ went wrong first, 🔗 others wait for it) and the
     chain "Evidence + Evidence → Root cause: email sender".
   - Verdict card: "Root cause: emailservice (email sender) · Confidence: High".
3. **Obvious answer vs Not Lupus** → *Show the real answer*: ✗ obvious, ✓ Not Lupus.
4. (optional) **"Train Ticket: when the obvious suspect IS guilty"** → "✓ Root cause … this time they would be right".

On questions → **Expert**: evidence ids and raw observations, dependency graph, Red Herring mode, full
tables (baselines, RE3, robustness), confidence formula. The fault type is shown there as **AUXILIARY**.

## Backup plan — if the laptop, network or browser fails

1. **No dataset / API down** → the UI switches to the saved results automatically (Simple view shows a small
   "saved results" tag; Expert shows `OFFLINE · precomputed`). All five prepared incidents, the Overview and
   Red Herring (Expert, 3 decoys per incident) still work.
2. **UI does not start at all** → present from screenshots in `docs/img/` in this order:
   - `simple-overview.jpeg` — 9 of 10 vs 5 of 10, the three cards
   - `simple-investigation.jpeg` — the full story of the checkout incident (steps 1–3 + verdict)
   - `simple-compare.jpeg` — obvious answer ✗ vs Not Lupus ✓
   - for questions: `dashboard.jpeg` (all tables), `investigation.jpeg` (Expert), `herring.jpeg` (red herring)
3. **Projector only, no laptop**: slides 1–4 carry the whole argument; the demo is supporting evidence.
Rehearse on the presenting laptop: `python tasks.py setup && python tasks.py demo` (no dataset needed).

---

## Jury Q&A — prepared answers

**"Isn't restricting to 15 services a label leak?"** Yes — it is derived from the RE2 labels. That is why
the headline uses *all services*. On RE3 the prior is plainly broken: in 21 of 90 cases the true service is
not in the list. We report the restricted numbers (holdout 93.7 %) only for comparability.

**"You get inject_time — isn't that cheating?"** It is the RCAEval protocol: RCA starts after an alert, so
the incident start is known. With the start off by ±60 s holdout accuracy is 92.5 %, by ±240 s (a third of
the window) 88.7 % — a 1.7-point drop (our first rule: 79.5 → 69.0 %).

**"Why doesn't an LLM decide?"** A model can invent evidence and its confidence is not calibrated. Ranking
and confidence are deterministic formulas over measured data; every sentence cites evidence ids that exist
(unit-tested).

**"How robust is it really?"** Symmetric corruption — 60 % missing cells, 3σ noise, 5 % spikes, 60 % of
services 2 minutes late, start time off by 4 minutes — does not move accuracy, because evidence is a ratio
of 12-minute window means and zero-mean corruption cancels (holdout: 90.0–91.6 % vs 90.4 % clean). What does
hurt are **asymmetric false signals**: a severe planted false lead fools Not Lupus 23.0 % of the time on holdout
(accuracy 73.2 %) vs 78.7 % for a rule without layer C. That is where accuracy starts to fall.

**"Your BARO number looks low."** We checked our reimplementation column-by-column against RCAEval's code
(0 difference on 8,620 columns). BARO metric-only blames idle databases: their disk I/O has zero spread
before the incident, so RobustScaler uses a spread of 1 and raw bytes win. It is not on the main slide; the
paper's multi-source BARO was not reimplemented, so numbers are not comparable to the paper.

**"Where does it fail?"** Holdout: 23 misses, 12 of them Train Ticket memory/loss (partial traces, callers'
log storms). RE3: Sock Shop 67 % (no traces). Known pattern: a network delay on a caller can make its callee
look guilty. Fault type is an auxiliary signal only (67–69 % on holdout, fitted on 30 dev cases).

**"Correlation is not causation."** Agreed, and the UI says so. Onset order and trace slowdowns are evidence
of propagation; the decision rests on each service's deviation from its own baseline plus where in the call
graph the slowdown starts.

**"Overfit to RE2?"** All tuning on 30 dev cases; holdout run once; then RE3 — a different fault family —
with the engine frozen: 83.3 %.
