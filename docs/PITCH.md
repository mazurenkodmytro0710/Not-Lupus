# Not Lupus — pitch (3–5 min) and demo script

All numbers below come from `eval/results/*.json` (holdout = 239 RE2 cases, run once after the
engine was frozen). Run the demo with `python tasks.py demo` → http://127.0.0.1:8000. Without the
dataset the UI runs the five prepared cases from the offline bundle (badge "OFFLINE").

## 0:00–0:30 · Hook (problem)
"Checkout is slow. The dashboard screams: *currencyservice* has the highest CPU. Every naive
system blames it. It's innocent — it was that busy before the incident too. Not Lupus is the
Dr. House of incidents: it saves the obvious suspect, then tries to prove itself wrong."

## 0:30–2:30 · Live demo (explainability 20 % + anti-bias 25 %)
Dashboard → card **"Boutique checkout is slow — CPU points at currency"** → *Replay investigation*.
1. **Incident**: which services left their own baseline.
2. **Initial hypothesis, saved**: currencyservice (highest mean CPU).
3. **Hypothesis board**: currencyservice ✖ — "its CPU was already high before the incident
   (30.08 → 30.29, +1 %): high is not the same as changed"; checkoutservice ✖ and frontend ✖ —
   "its calls to emailservice got slower: looks like a downstream effect".
4. **Dependency graph** (from traces): frontend → checkout +1105 % → email +5044 %, red edges.
   **Timeline**: emailservice leaves its baseline at +2 s, checkout +18 s, frontend +44 s.
5. **Final diagnosis**: emailservice, fault *mem* (memory +286 % with CPU), confidence 99 %
   (formula on screen), chain `m.emailservice.latency-90 + o.emailservice + s.emailservice + … → emailservice`.
   Click any evidence id → the raw observation. *Reveal ground truth* → ✔ emailservice (mem).
6. **Red Herring mode**: plant a CPU burst + 300 fake ERROR log lines on checkoutservice →
   "diagnosis unchanged: emailservice".
7. Optional (30 s): **"Train Ticket: when the obvious suspect IS guilty"** → verdict ACCEPTED.
   Anti-bias is not contrarianism.

## 2:30–3:30 · Accuracy (35 %) — Dashboard, holdout block
| top-1 on 239 unseen cases | all services (no prior) | restricted prior |
|---|---|---|
| naive "highest CPU" | 48.1 % | 55.2 % |
| N-Sigma (reimpl.) | 74.5 % | 90.8 % |
| BARO RobustScorer (reimpl.) | 23.0 % | 82.0 % |
| our team's first rule (main) | 79.5 % | 88.3 % |
| **Not Lupus** | **90.4 %** | **93.7 %** (top-3 98.7 %) |

Anti-bias on holdout (all services): when Not Lupus keeps the obvious suspect it is right
103/103 times; it overturned it 136 times and found the true cause in 113 of them.
Robustness (dev-30): under a planted red herring the base rule is fooled 30 % of the time,
Not Lupus 6.7 %. Missing values, noise, outliers, delayed series, ±60 s jitter: no loss
(see honest caveat below). Robustness was measured on dev-30 only — the holdout robustness run
was stopped by the machine (low memory) and not repeated.

## 3:30–4:15 · How (technical execution 20 %)
- Evidence pack: each service vs **its own** pre-incident baseline (metrics + Drain3 log templates).
- Layer **C — corroboration**: logs may corroborate a metric signal but cannot accuse alone.
- Layer **T — trace locus**: where calls slow down but the service's own calls do not.
- Each layer was A/B-tested on 30 dev cases and kept only if it helped; holdout run once, frozen
  hashes in the repo. FastAPI + React, 58 tests, one-command run, offline fallback.

## 4:15–4:45 · Close
"Not Lupus doesn't guess. It writes down the obvious answer, tries to break it with data, and
shows you every piece of evidence. 90 % on unseen incidents with no prior knowledge — and it tells
you when it isn't sure."

---

## Jury Q&A — prepared answers

**"Isn't restricting to 15 services a label leak?"** Yes, it is a label-derived prior, which is why
our headline is the *all services* mode (90.4 %, every container including DBs is a candidate).
We report the restricted number only for comparability with the first version and with papers.

**"You get inject_time — isn't that cheating?"** It is the standard RCAEval protocol: root-cause
analysis starts after an alert fires, so the incident start is known. We tested a ±60 s wrong
start time: no accuracy loss on dev (window means are robust to a 60 s shift of a 720 s window).

**"Why doesn't an LLM decide?"** Because a model can invent evidence and its confidence is not
calibrated. Our ranking and confidence are deterministic formulas over measured data; every
sentence of the explanation cites evidence ids that exist in the investigation (unit-tested).
An LLM could only paraphrase — we didn't need it.

**"How robust is it really?"** Honest answer: against *mild* corruption (20 % missing cells,
0.5σ noise, 0.5 % spikes, 30 s delayed series, ±60 s jitter) accuracy does not move, because the
evidence is a 12-minute window average and true faults change metrics by 10–1000×. We did not
test extreme corruption. The real weakness was **false leads in logs**: retry storms and fake
error bursts. That is what layer C fixes (fooled 30 % → 6.7 % on dev).

**"Where does it fail?"** Fault type is right only 67–69 % of the time on holdout (the signature
tree was fitted on 30 cases and overfit: dev 90 %). Of the 23 holdout misses (all services),
12 are Train Ticket mem (7) and loss (5), where traces are partial (no DBs, no UI gateway in TT
traces) and callers' log storms compete with weak metric signals. One dev
example: a network delay on checkout makes its callee emailservice look slow; traces cannot tell
which side of the link is delayed, and we pick the callee.

**"Correlation is not causation."** Agreed — the UI says it explicitly. Onset order and trace
slowdowns are evidence of propagation; the decision rests on each service's deviation from its
own baseline plus where in the call graph the slowdown starts.

**"Is it overfit to RE2?"** All tuning used 30 dev cases; the 239 holdout cases were run once.
Thresholds are few and physically motivated; they are listed in the code with the reason.
Generalisation to other systems (RE1/RE3) is untested.

**"Sock Shop has no traces?"** Correct — RE2 has none for Sock Shop. We don't draw a graph we
can't prove; diagnosis there uses metrics and logs (95 % top-1 on holdout SS, all services).
