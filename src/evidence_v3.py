"""Evidence pack, rule v3. Changes ONLY the log part of the v2 pack (src/evidence.py).

v2 stays frozen and in use (agent, demo, earlier evals); v3 is a separate module so the
v2 hashes in eval/FROZEN.md stay valid. Scoring is unchanged: src/scoring.py ranks a v3
pack exactly like a v2 pack.

Unchanged from v2 (imported, not copied)
- Metric deltas: src.evidence.metric_deltas, METRICS, FLOOR. The metric signal is
  computed exactly as in v2.
- Windows: before = timestamps < inject_time, after = timestamps >= inject_time.
- Drain3 per service, TOP_K templates by count increase.

Change 1: duration masking
- Before Drain3 mining, duration tokens are masked to one placeholder <DUR>, via
  Drain3's own regex masking (MaskingInstruction), placed before the generic number
  mask. Covered: a number directly followed by a unit (ns, us, µs, μs, ms, s, m, h),
  including Go-style compound durations (1m2.5s), and "12 ms" / "450 µs" with one space
  (sub-second units only). So "took=986.904µs" and "took=2.919187ms" map to the same
  token "took=<DUR>", and a latency shift between units no longer creates a new template.

Change 2: log coverage check (threshold fixed before any run)
- Pre-injection window = [first metrics timestamp, inject_time).
- Coverage of a service = share of 60-second buckets of that window that contain at
  least one log row of the service (container_name == service).
- LOG_COVERAGE_MIN = 0.5. If the service has no log rows before inject_time, or its
  coverage is < 50%, its log signal is set to 0: `logs` is None and
  `logs_unavailable` = {"reason": ..., "coverage": ...}.
- Services without any log rows (or cases without logs) also get `logs_unavailable`
  with the reason; their log signal was already 0 in v2.
"""

from __future__ import annotations

from collections import Counter

import pandas as pd
from drain3 import TemplateMiner
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

from src.evidence import _MASKS, TOP_K, metric_deltas

RULE_VERSION = "v3"
LOG_COVERAGE_MIN = 0.5
COVERAGE_BUCKET_S = 60

_UNIT = r"(?:ns|us|µs|μs|ms|s|m|h)"
_NUM = r"\d+(?:\.\d+)?"
# Not preceded by a letter/digit/dot (so hex ids and versions are not hit); the unit must
# end the token (no letter/digit after it), so "5min", "10users", "3sec" are not durations.
DURATION = (rf"(?<![A-Za-z0-9.]){_NUM}(?:{_UNIT}(?:{_NUM}{_UNIT})*|\s(?:ns|us|µs|μs|ms))"
            rf"(?![A-Za-z0-9µμ])")

# v2 masks in v2 order, with <DUR> inserted right before the generic number mask.
_MASKS_V3 = [m for m in _MASKS if m[1] != "NUM"] + [(DURATION, "DUR")] + [m for m in _MASKS if m[1] == "NUM"]


def new_miner() -> TemplateMiner:
    cfg = TemplateMinerConfig()
    cfg.masking_instructions = [MaskingInstruction(p, name) for p, name in _MASKS_V3]
    return TemplateMiner(config=cfg)


def template_deltas(messages: list[str], is_after: list[bool], top_k: int = TOP_K) -> dict:
    """Same as src.evidence.template_deltas, with the v3 masking."""
    miner = new_miner()
    before, after = Counter(), Counter()
    for msg, aft in zip(messages, is_after):
        cid = miner.add_log_message(str(msg))["cluster_id"]
        (after if aft else before)[cid] += 1
    rows = [
        {"template": miner.drain.id_to_cluster[cid].get_template(),
         "before": before[cid], "after": after[cid], "delta": after[cid] - before[cid]}
        for cid in set(before) | set(after)
    ]
    rows.sort(key=lambda r: (-r["delta"], r["template"]))
    return {"n_before": sum(before.values()), "n_after": sum(after.values()),
            "n_templates": len(rows), "top_templates": rows[:top_k]}


def pre_window_coverage(timestamps: pd.Series, window_start: int, inject_time: int) -> float:
    """Share of 60 s buckets in [window_start, inject_time) with at least one row."""
    n_buckets = -(-(inject_time - window_start) // COVERAGE_BUCKET_S)  # ceil
    if n_buckets <= 0:
        return 0.0
    pre = timestamps[(timestamps >= window_start) & (timestamps < inject_time)]
    covered = ((pre - window_start) // COVERAGE_BUCKET_S).nunique()
    return covered / n_buckets


def log_deltas(logs: pd.DataFrame | None, inject_time: int, window_start: int,
               service: str) -> tuple[dict | None, dict | None]:
    """Returns (log evidence or None, logs_unavailable or None)."""
    if logs is None:
        return None, {"reason": "case has no logs.parquet", "coverage": 0.0}
    sub = logs[logs["container_name"] == service]
    if sub.empty:
        return None, {"reason": "no log rows for this service", "coverage": 0.0}
    coverage = pre_window_coverage(sub["timestamp"], window_start, inject_time)
    if not (sub["timestamp"] < inject_time).any():
        return None, {"reason": "no log rows before inject_time", "coverage": 0.0}
    if coverage < LOG_COVERAGE_MIN:
        return None, {"reason": f"pre-injection log coverage {coverage:.0%} < {LOG_COVERAGE_MIN:.0%}",
                      "coverage": round(coverage, 3)}
    sub = sub.sort_values("timestamp", kind="mergesort")
    out = template_deltas(sub["message"].tolist(), (sub["timestamp"] >= inject_time).tolist())
    out["coverage"] = round(coverage, 3)
    return out, None


def evidence_pack(case: dict, candidates: list[str]) -> dict:
    """case: output of src.loader.load_case. Returns {service: evidence} (v3)."""
    window_start = int(case["metrics"]["time"].min())
    pack = {}
    for s in candidates:
        ev = metric_deltas(case["metrics"], case["inject_time"], s)
        ev["logs"], ev["logs_unavailable"] = log_deltas(case["logs"], case["inject_time"], window_start, s)
        pack[s] = ev
    return pack
