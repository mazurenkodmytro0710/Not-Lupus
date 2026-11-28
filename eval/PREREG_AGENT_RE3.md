# Pre-registration: first run of the frozen agent on RE3

Written: 2026-11-28 16:53:32 CET, before any agent request on RE3. Base commit f758300. Not changed after results are seen.

## What is run

- **Agent:** frozen as in `eval/FROZEN_AGENT_v2.md` (`prompts/house_v1.md`, `src/house_agent.py`,
  `src/agent_eval.py`, hashes verified before writing this file). It consumes the frozen v2
  evidence pack (`eval/FROZEN.md`). No code, prompt or validator change. The agent was never
  tuned or checked on RE3.
- **Runner:** `src/agent_eval_re3.py` (new). It only imports the frozen functions; the frozen
  harness `src/agent_eval.py` is hardcoded to the RE2 sets and is not edited.
- **Set:** all 90 RE3 cases of `eval/cases_re3.json`. No RE1 or RE2 case.
- **Candidates:** the rule's set (a) from `src/eval_re3.py`: all services with a `_cpu` column,
  no labels. Counts per case: ob [11], ss [15], tt [68].
- **Anonymisation:** opaque ids `case_01` ... `case_90`; mapping in `eval/agent_case_map_re3.json`;
  each agent input is checked not to contain any RCAEval case name before it is sent.
- **API limits:** 4 parallel requests, 60 per minute, `Retry-After` on 429/503, at most 3
  retries per call, then the run stops.

## Budget rule (fixed before running)

- Per-case cap: 40,000 tokens (frozen `CASE_TOKEN_CAP`); max output per call 8192 (frozen).
- Input estimate per call = characters of (system prompt + agent input + tool schema) /
  3.15 chars per token. 3.15 is the minimum chars/token measured on the first calls of the
  leak-free dev13_v3 run (range 3.15 to 3.29), i.e. the conservative end.
- A case is **over budget** if estimated input + max output > cap, i.e. one single call may
  exceed the cap. Over-budget cases are **not run and not truncated** (the candidate list is
  never cut); they are recorded and count as agent misses.
- Result of the estimate: **27 of 90 cases are over budget**, all tt with 68 candidates
  (estimated input 31.9k to 35.3k tokens per call). The 3 tt cases that are run:
  `re3tt_ts-auth-service_f1_4`, `re3tt_ts-auth-service_f2_4`, `re3tt_ts-auth-service_f3_4`.
  Over-budget cases: `re3tt_ts-auth-service_f1_1`, `re3tt_ts-auth-service_f1_2`, `re3tt_ts-auth-service_f1_3`, `re3tt_ts-auth-service_f2_1`, `re3tt_ts-auth-service_f2_2`, `re3tt_ts-auth-service_f2_3`, `re3tt_ts-auth-service_f3_1`, `re3tt_ts-auth-service_f3_2`, `re3tt_ts-auth-service_f3_3`, `re3tt_ts-auth-service_f4_1`, `re3tt_ts-auth-service_f4_2`, `re3tt_ts-auth-service_f4_3`, `re3tt_ts-route-service_f1_1`, `re3tt_ts-route-service_f1_2`, `re3tt_ts-route-service_f1_3`, `re3tt_ts-route-service_f2_1`, `re3tt_ts-route-service_f2_2`, `re3tt_ts-route-service_f2_3`, `re3tt_ts-route-service_f3_1`, `re3tt_ts-route-service_f3_2`, `re3tt_ts-route-service_f3_3`, `re3tt_ts-route-service_f3_4`, `re3tt_ts-route-service_f3_5`, `re3tt_ts-route-service_f3_6`, `re3tt_ts-route-service_f4_1`, `re3tt_ts-route-service_f4_2`, `re3tt_ts-route-service_f4_3`.

## What is reported

- Agent top-1 / top-3 on all 90 cases (over-budget = miss), overall, per system, per fault.
- Agent vs rule v3 set (a) (from `eval/results_rule_re3.json`) on the same 90 cases, and on the
  subset of 63 cases that were run.
- Obvious suspect: rejections and how many were correct; acceptances and how many were correct.
- Over-budget count, consistency rejections, truncations, failures, total tokens (also in
  `eval/agent_usage.json`, run `re3_agent`, suite RE3).
- Note: the agent reads the v2 evidence pack, the rule is v3; this is the comparison asked for.
