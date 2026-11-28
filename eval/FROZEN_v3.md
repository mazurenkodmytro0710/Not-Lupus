# Frozen evidence rule v3

Frozen: 2026-11-28 15:30:04 CET, after the dev-30 v2-vs-v3 comparison (`eval/results_rule_v3_dev30.json`; base commit ddb5a9d, working tree with v3). The hashes of `src/evidence_v3.py` and `src/eval_rule_v3.py` were recorded before that run (15:28:33) and are unchanged. No RE2 holdout case was used for v3.

v3 = v2 + duration masking (`<DUR>`) before Drain3 + log coverage check (log signal 0 if no pre-injection rows or < 50% of 60 s buckets covered). Metric signal and scoring are unchanged.

SHA256:

```
2ec89000dea4ac7f7932ae4b8843e9df6ad480144aa6f60e4194103baf8ba94e  src/evidence_v3.py
c4fcea00e00854fc9be9737d5c91152e3611789f529a20902d0c7741a59ff41a  src/scoring.py
b1f0ad7ca2d9421dab8b1b9cec776ece5d20fb98d628399c17fe81e04e41ce6c  src/candidates.py
68265d7777360a7fa9c564706ebb744b574ca0dc0a7c3789113c4b82254c9116  src/evidence.py
```

- `src/evidence_v3.py`: the v3 evidence pack (new file).
- `src/scoring.py`: unchanged from v2, used as is.
- `src/candidates.py`: unchanged from v2, used as is.
- `src/evidence.py`: unchanged v2 module; v3 imports `metric_deltas`, `TOP_K` and the v2 masks from it, so it is part of v3 as well.

`eval/FROZEN.md` (v2) is unchanged and still valid: v2 stays in use by the agent (`FROZEN_AGENT_v2.md`) and the demo.

Verify: `shasum -a 256 src/evidence_v3.py src/scoring.py src/candidates.py src/evidence.py`
