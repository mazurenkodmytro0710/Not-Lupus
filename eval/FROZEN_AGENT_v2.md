# Frozen HouseOps agent, v2

Frozen: 2026-11-28 15:04:18 CET, after the case_id leak fix and before the dev-13 v3 and holdout-v2 runs (base commit cb9d60d, working tree with the fix). Supersedes `FROZEN_AGENT.md` (invalid: leaked ground truth via case_id).

Model `deepseek-v4.1-flash`, mode `tools`, prompt `house_v1`, max_tokens 8192, max 3 attempts per case, 1 truncation retry. The model sees cases only under opaque ids (`case_NN`).

SHA256:

```
6ec95cfc11c2746b8caf327a99b6d1dde61e69762d05ca4d3c3cce7eacb76ef3  prompts/house_v1.md
4d836ed621640295b37367ea2d9340f62606bbb55c806b8bc575ac21cf6b2d63  src/house_agent.py
139c636fb13a7390167c9d34a56874af1dad1fd9ba9bf455766d06efe9639a0f  src/agent_eval.py
```

- `prompts/house_v1.md`: system prompt (unchanged since v1).
- `src/house_agent.py`: agent loop, PERUN client, input builder **and the validator** (`validate_output`, incl. consistency rules). The validator is not a separate file, so this hash covers it.
- `src/agent_eval.py`: eval runner, opaque-id mapping, holdout-v2 sampling (seed 43).
- Leak guard: `tests/test_agent_leak.py` (fails on the pre-fix code, passes on this one).
- The evidence pack it consumes is frozen separately in `eval/FROZEN.md`.

Verify: `shasum -a 256 prompts/house_v1.md src/house_agent.py src/agent_eval.py`

Nothing in these files may change after the holdout-v2 results are seen.
