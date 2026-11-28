> **Invalid freeze: leaked ground truth via case_id. Superseded by FROZEN_AGENT_v2.md.**

# Frozen HouseOps agent

Frozen: 2026-11-28 14:56:23 CET, after the dev-13 v2 run and before sampling / running holdout-30 (base commit cb9d60d, working tree with this step's fixes).

Model `deepseek-v4.1-flash`, mode `tools`, prompt `house_v1`, max_tokens 8192, max 3 attempts per case, 1 truncation retry.

SHA256:

```
6ec95cfc11c2746b8caf327a99b6d1dde61e69762d05ca4d3c3cce7eacb76ef3  prompts/house_v1.md
d5d08b6ba0ec632f6929dc07497752bc8e4197a9e69308acc5b5045e724b4a8f  src/house_agent.py
f8a4494e9f8935ae4158a31d2248f974eda1f36cface6ddade7de1c14fc30e22  src/agent_eval.py
```

- `prompts/house_v1.md`: system prompt (unchanged since v1).
- `src/house_agent.py`: agent loop, PERUN client **and the validator** (`validate_output`, incl. consistency rules).
- `src/agent_eval.py`: eval runner and holdout sampling (seed 42).
- The evidence pack it consumes is frozen separately in `eval/FROZEN.md`.

Verify: `shasum -a 256 prompts/house_v1.md src/house_agent.py src/agent_eval.py`

Nothing in these files may change after the holdout-30 results are seen.
