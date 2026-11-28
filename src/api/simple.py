"""Extra, presentation-only data for the UI's Simple view. Added to /api/investigate as the new field
`simple`; existing fields are untouched and the engine (src/engine, frozen) is not modified.

- services:    every candidate with its frozen evidence score (src/scoring.py) and a status for the
               colour grid: "root" (diagnosed cause), "unusual" (score >= UNUSUAL_MIN) or "normal".
- series:      3-4 lines for a plain chart: each line is one service's leading metric divided by that
               service's own normal level (median before the incident), averaged into STEP_S buckets.
               1.0 = normal; t = seconds relative to the incident start.
- start_utc:   incident start as a clock time (UTC; RE2 has no local time zone information).
Nothing here is used for the diagnosis.
"""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd

from src.evidence import FLOOR
from src.scoring import score_service

UNUSUAL_MIN = 0.5   # same threshold the engine uses to call a service "deviating" (DETECT_MIN)
STEP_S = 10
N_LINES = 4


def _leading_metric(f: dict, service: str, top_signal: str | None) -> str | None:
    metrics = f["pack"][service]["metrics"]
    if top_signal and top_signal.startswith("metric:") and top_signal[7:] in metrics:
        return top_signal[7:]
    if metrics:  # log-led service: show its strongest metric instead
        return max(metrics, key=lambda m: metrics[m]["rel_change"])
    return None


def _line(metrics: pd.DataFrame, inject: int, service: str, metric: str) -> list[float | None]:
    t = metrics["time"].to_numpy(dtype="float64")
    v = metrics[f"{service}_{metric}"].to_numpy(dtype="float64")
    before = v[t < inject]
    base = float(np.nanmedian(before)) if np.any(~np.isnan(before)) else float("nan")
    floor = FLOOR.get(metric, 1.0)
    base = floor if np.isnan(base) else max(abs(base), floor)
    bucket = np.floor((t - inject) / STEP_S).astype(int)
    frame = pd.DataFrame({"b": bucket, "v": v / base}).groupby("b")["v"].mean()
    return [None if np.isnan(x) else round(float(x), 3) for x in frame.to_numpy()]


def build_simple(f: dict, inv: dict, metrics: pd.DataFrame | None) -> dict:
    root, obvious = inv["diagnosis"]["root_cause"], inv["obvious_suspect"]["service"]
    infos = {s: score_service(f["pack"][s]) for s in inv["ranking"]}
    services = [{"service": s, "score": infos[s]["score"],
                 "status": "root" if s == root else ("unusual" if infos[s]["score"] >= UNUSUAL_MIN else "normal")}
                for s in inv["ranking"]]
    out = {"services": services, "unusual_min": UNUSUAL_MIN,
           "start_utc": datetime.fromtimestamp(f["inject_time"], tz=timezone.utc).strftime("%H:%M UTC"),
           "series": None}
    if metrics is None:
        return out
    picks = list(dict.fromkeys([root, obvious] + inv["ranking"][:N_LINES]))[:N_LINES]
    lines = []
    for s in picks:
        m = _leading_metric(f, s, infos[s]["top_signal"])
        if m and f"{s}_{m}" in metrics.columns:
            role = "root" if s == root else ("obvious" if s == obvious else "other")
            lines.append({"service": s, "metric": m, "role": role, "values": _line(metrics, f["inject_time"], s, m)})
    t0 = int(np.floor((metrics["time"].min() - f["inject_time"]) / STEP_S))
    n = max((len(x["values"]) for x in lines), default=0)
    out["series"] = {"step_s": STEP_S, "t": [(t0 + i) * STEP_S for i in range(n)], "lines": lines}
    return out
