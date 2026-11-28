"""Anomaly onset per service: when did each service start to deviate from its own baseline?

For every `<service>_<metric>` column:
- baseline = samples before inject_time; centre = median, spread = 1.4826 * MAD,
  with a per-metric floor (src.evidence.FLOOR / 10) so flat series do not explode;
- the series is smoothed with a 5-sample rolling median (1 sample = 1 s in RE2);
- onset = first time t >= inject_time - LOOKBACK_S at which the smoothed value stays above
  centre + Z * spread for SUSTAIN consecutive samples (increases only, like the evidence rule).
Service onset = earliest metric onset; the metric is reported as the leading signal.

Onset is evidence about ORDER, not proof of causation: the explanation says so.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from src.evidence import FLOOR, METRICS

Z = 5.0
SUSTAIN = 10
SMOOTH = 5
LOOKBACK_S = 60


def metric_onset(time: np.ndarray, values: np.ndarray, inject_time: int, floor: float) -> float | None:
    """Seconds relative to inject_time of the first sustained upward deviation, or None."""
    before = values[time < inject_time]
    before = before[~np.isnan(before)]
    if before.size < 30:
        return None
    centre = float(np.median(before))
    spread = max(1.4826 * float(np.median(np.abs(before - centre))), floor / 10)
    smooth = pd.Series(values).rolling(SMOOTH, min_periods=1, center=True).median().to_numpy()
    above = (smooth > centre + Z * spread) & (time >= inject_time - LOOKBACK_S)
    if not above.any():
        return None
    run = np.convolve(above.astype(int), np.ones(SUSTAIN, dtype=int), mode="valid")
    starts = np.flatnonzero(run == SUSTAIN)
    if starts.size == 0:
        return None
    return float(time[starts[0]] - inject_time)


def service_onsets(metrics: pd.DataFrame, inject_time: int, services: list[str]) -> dict[str, dict]:
    """{service: {"onset_s": float|None, "metric": str|None, "per_metric": {metric: onset}}}."""
    time = metrics["time"].to_numpy(dtype="float64")
    out = {}
    for s in services:
        per = {}
        for m in METRICS:
            col = f"{s}_{m}"
            if col in metrics.columns:
                t = metric_onset(time, metrics[col].to_numpy(dtype="float64"), inject_time, FLOOR[m])
                if t is not None:
                    per[m] = t
        lead = min(per, key=lambda k: (per[k], k)) if per else None
        out[s] = {"onset_s": per[lead] if lead else None, "metric": lead, "per_metric": per}
    return out
