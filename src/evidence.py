"""Per-service evidence pack for one case: metric deltas + log-template deltas. No LLM.

Windows: "before" = timestamps < inject_time, "after" = timestamps >= inject_time.

Metric deltas
- Metrics: latency-50, latency-90, error, workload, cpu, mem, socket, diskio
  (column `<service>_<metric>`).
- before / after = mean of the column in each window, NaN skipped.
- rel_change = (after - before) / max(|before|, FLOOR[metric]).
  The floor is a fixed constant per metric, in that metric's own units (metrics
  differ by orders of magnitude, e.g. mem ~1e7 bytes vs latency ~1e-3 s), and
  only protects against division by a near-zero baseline.
- If the column is missing, or either window is all NaN, the metric is left
  out and its name is recorded in `missing_metrics`.

Log-template deltas
- Drain3 templates are mined separately per service (`container_name`), on that
  service's messages in time order, with simple masking of timestamps, UUIDs,
  IPs, hex ids and numbers.
- Each line is counted in its window under the cluster it was assigned to; the
  reported template text is the cluster's final template.
- Keep the TOP_K templates with the largest count increase (after - before).
- `logs` is None when the case has no logs or the service has no log lines.

The pack is not ranked here; see src/scoring.py.
"""

from __future__ import annotations

from collections import Counter

import pandas as pd
from drain3 import TemplateMiner
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

METRICS = ["latency-50", "latency-90", "error", "workload", "cpu", "mem", "socket", "diskio"]

FLOOR = {
    "latency-50": 1e-3,  # seconds (1 ms)
    "latency-90": 1e-3,  # seconds (1 ms)
    "error": 1.0,        # errors per interval
    "workload": 1.0,     # requests per interval
    "cpu": 0.1,          # CPU usage units as in the data
    "mem": 1e6,          # bytes (1 MB)
    "socket": 1.0,       # open sockets
    "diskio": 1e3,       # disk I/O units as in the data
}

TOP_K = 5

_MASKS = [
    (r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?Z?", "TS"),
    (r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", "UUID"),
    (r"\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?", "IP"),
    (r"\b[0-9a-fA-F]{16,}\b", "HEX"),
    (r"(?<![A-Za-z])-?\d+(?:\.\d+)?", "NUM"),
]


def relative_change(before: float, after: float, floor: float) -> float:
    return (after - before) / max(abs(before), floor)


def metric_deltas(metrics: pd.DataFrame, inject_time: int, service: str) -> dict:
    before_mask = metrics["time"] < inject_time
    out, missing = {}, []
    for m in METRICS:
        col = f"{service}_{m}"
        if col not in metrics.columns:
            missing.append(m)
            continue
        before = metrics.loc[before_mask, col].mean(skipna=True)
        after = metrics.loc[~before_mask, col].mean(skipna=True)
        if pd.isna(before) or pd.isna(after):
            missing.append(m)
            continue
        out[m] = {
            "before": float(before),
            "after": float(after),
            "rel_change": float(relative_change(before, after, FLOOR[m])),
        }
    return {"metrics": out, "missing_metrics": missing}


def _new_miner() -> TemplateMiner:
    cfg = TemplateMinerConfig()
    cfg.masking_instructions = [MaskingInstruction(p, name) for p, name in _MASKS]
    return TemplateMiner(config=cfg)


def template_deltas(messages: list[str], is_after: list[bool], top_k: int = TOP_K) -> dict:
    """Mine templates over `messages` (in time order) and count them per window."""
    miner = _new_miner()
    before, after = Counter(), Counter()
    for msg, aft in zip(messages, is_after):
        cid = miner.add_log_message(str(msg))["cluster_id"]
        (after if aft else before)[cid] += 1
    rows = [
        {
            "template": miner.drain.id_to_cluster[cid].get_template(),
            "before": before[cid],
            "after": after[cid],
            "delta": after[cid] - before[cid],
        }
        for cid in set(before) | set(after)
    ]
    rows.sort(key=lambda r: (-r["delta"], r["template"]))
    return {
        "n_before": sum(before.values()),
        "n_after": sum(after.values()),
        "n_templates": len(rows),
        "top_templates": rows[:top_k],
    }


def log_deltas(logs: pd.DataFrame | None, inject_time: int, service: str) -> dict | None:
    if logs is None:
        return None
    sub = logs[logs["container_name"] == service]
    if sub.empty:
        return None
    sub = sub.sort_values("timestamp", kind="mergesort")
    return template_deltas(sub["message"].tolist(), (sub["timestamp"] >= inject_time).tolist())


def evidence_pack(case: dict, candidates: list[str]) -> dict:
    """case: output of src.loader.load_case. Returns {service: evidence}."""
    pack = {}
    for s in candidates:
        ev = metric_deltas(case["metrics"], case["inject_time"], s)
        ev["logs"] = log_deltas(case["logs"], case["inject_time"], s)
        pack[s] = ev
    return pack
