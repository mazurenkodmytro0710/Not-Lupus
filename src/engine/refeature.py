"""Fast feature rebuild for robustness experiments (eval/noise.py).

compute_features (src/engine/features.py, frozen) recomputes everything, including Drain3 log
mining and the trace join, which dominate the cost. Most corruptions only change METRICS, so here
the metric-dependent parts are recomputed with the very same functions and the cached log / trace
parts are reused. tests/test_noise.py checks that with unchanged metrics the result equals the
cached features exactly.

- with_metrics:     metrics changed (missing values, noise, outliers, delayed series)
- without_sources:  logs and traces lost
- with_decoy_logs:  metrics changed + new log lines for ONE service (red herring)
Corruptions that move inject_time change every window -> full recompute (not here).
"""

from __future__ import annotations

import copy

import pandas as pd

from src.engine.onset import service_onsets
from src.evidence import log_deltas, metric_deltas


def with_metrics(f: dict, metrics: pd.DataFrame) -> dict:
    inject = f["inject_time"]
    services = f["services"]
    new = copy.deepcopy(f)
    for s in services:
        md = metric_deltas(metrics, inject, s)
        new["pack"][s]["metrics"] = md["metrics"]
        new["pack"][s]["missing_metrics"] = md["missing_metrics"]
    new["cpu"] = {s: float(metrics[f"{s}_cpu"].mean()) for s in services if f"{s}_cpu" in metrics.columns}
    new["onsets"] = service_onsets(metrics, inject, services)
    return new


def without_sources(f: dict) -> dict:
    new = copy.deepcopy(f)
    for s in new["services"]:
        new["pack"][s]["logs"] = None
    return {**new, "edges": [], "has_logs": False, "has_traces": False}


def with_decoy_logs(f: dict, metrics: pd.DataFrame, logs: pd.DataFrame | None, decoy: str) -> dict:
    new = with_metrics(f, metrics)
    if decoy in new["pack"]:
        new["pack"][decoy]["logs"] = log_deltas(logs, f["inject_time"], decoy)
    return new
