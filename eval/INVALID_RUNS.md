# Invalid agent runs: ground-truth leak via `case_id`

## What leaked

`build_agent_input()` in `src/house_agent.py` put the real case name into the agent input
(`"case_id": "re2tt_ts-auth-service_delay_2"`), and `diagnose()` sent that input to the
model as the user message. RCAEval case names encode the labels:
`re2<system>_<root-cause service>_<fault type>_<run>`. So every request told the model the
answer (service and fault type).

The answers never cited the case name, but the effect is clear: in the leaky runs the
agent named the correct fault type in **55 of 55** answers. After the fix it is **7 of 12**
(dev-13 v3) and **14 of 30** (holdout-v2), because the fault type is not directly
visible in the evidence.

## Affected runs (all agent results before the fix)

| Run | File (moved out of the repo, not committed) | Freeze |
|---|---|---|
| dev13_v1 | `results_agent_dev10.json` (was committed in cb9d60d, removed from the tree since) | none |
| dev13_v2 | `results_agent_dev13_v2.json` | `FROZEN_AGENT.md` (marked invalid) |
| holdout30 (seed 42) | `results_agent_holdout30.json` | `FROZEN_AGENT.md` (marked invalid) |

The files are kept locally in `../invalid_runs_local/` for reference only.
`eval/cases_agent_holdout30.json` (the seed-42 sample) stays in the repo, because the
holdout-v2 sample is drawn from the cases NOT in it. `eval/agent_usage.json` keeps the
token usage of these runs (the tokens were spent); they are listed under `invalid_runs`.

**The frozen evidence rule is NOT affected** (no LLM, it never sees case names):
`results_evidence.json`, `results_holdout.json`, and the `frozen_rule` numbers in all
agent result files are valid.

## Numbers that must not be quoted

- Agent top-1 / top-3 of 100% / 100% on dev-10 (v1 and v2).
- Agent 2 of 3 (v1) and 3 of 3 (v2) on the 3 dev misses of the rule.
- Agent 30 of 30 (100%) top-1 / top-3 on holdout-30 (seed 42).
- All "obvious suspect rejected / accepted correctly" counts from these runs.
- Agent fault-type accuracy from these runs.

## Why the earlier check missed it

The only check was `assert "ground_truth" not in json.dumps(agent_input)`. It looked
for a key name, not for the labels themselves, and nobody treated the case name as label
data, although its format is the label. Nothing checked the serialized requests.

## Fix and guard

- The model sees cases only under opaque ids (`case_01`, ...). The mapping to real case
  names is written to `eval/agent_case_map_<run>.json` and used only by the eval code.
- `tests/test_agent_leak.py` captures every serialized request (system prompt, user and
  tool messages, tool schemas) and fails if any RCAEval case name appears as a substring, if
  a key `case_id` / `ground_truth` / `root_cause` / `source` appears, or if a fault-named
  key carries anything but the constant list of all fault types. It fails on the pre-fix
  code (2 of 4 tests) and passes on the fixed code.
- New freeze: `FROZEN_AGENT_v2.md`. Valid agent results: `results_agent_dev13_v3.json`,
  `results_agent_holdout30_v2.json`.
