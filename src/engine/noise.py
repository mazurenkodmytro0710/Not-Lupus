"""Controlled corruptions of one RE2 case for robustness experiments (eval/noise.py).

Every function returns a NEW case dict (inputs are never mutated) and is deterministic for a
given numpy Generator. Only `red_herring` needs to know a service to corrupt; the experiment
harness picks a decoy that is not the ground-truth service — that is experiment design, the
engine itself never sees the label.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MISSING_SHARE = 0.2         # share of metric cells set to NaN
NOISE_SIGMA = 0.5           # gaussian noise, in units of the column's pre-incident std
OUTLIER_SHARE = 0.005       # share of metric cells turned into spikes
OUTLIER_FACTOR = 10.0
DELAYED_SHARE = 0.3         # share of services whose telemetry arrives late
DELAY_S = 30
INJECT_JITTER_S = 60        # the reported incident start is off by this many seconds
HERRING_S = 120             # duration of the fake CPU burst on the decoy
HERRING_FACTOR = 5.0        # burst level = factor * decoy's pre-incident p95 CPU
HERRING_LOG_LINES = 300


def _metric_cols(metrics: pd.DataFrame) -> list[str]:
    return [c for c in metrics.columns if c != "time"]


def _with(case: dict, **changes) -> dict:
    return {**case, **changes}


def missing_values(case: dict, rng: np.random.Generator) -> dict:
    m = case["metrics"].copy()
    cols = _metric_cols(m)
    mask = rng.random((len(m), len(cols))) < MISSING_SHARE
    m[cols] = m[cols].mask(mask)
    return _with(case, metrics=m)


def missing_sources(case: dict, rng: np.random.Generator) -> dict:
    """Logs and traces lost entirely: the engine must fall back to metrics only."""
    return _with(case, logs=None, traces=None)


def noisy_metrics(case: dict, rng: np.random.Generator) -> dict:
    m = case["metrics"].copy()
    before = m["time"] < case["inject_time"]
    for c in _metric_cols(m):
        sd = float(m.loc[before, c].std(skipna=True) or 0.0)
        if sd > 0:
            m[c] = m[c] + rng.normal(0.0, NOISE_SIGMA * sd, len(m))
    return _with(case, metrics=m)


def outliers(case: dict, rng: np.random.Generator) -> dict:
    m = case["metrics"].copy()
    cols = _metric_cols(m)
    mask = rng.random((len(m), len(cols))) < OUTLIER_SHARE
    vals = m[cols].to_numpy(dtype="float64", copy=True)
    vals[mask] = vals[mask] * OUTLIER_FACTOR
    m[cols] = vals
    return _with(case, metrics=m)


def delayed_telemetry(case: dict, rng: np.random.Generator) -> dict:
    """Metrics of a random subset of services arrive DELAY_S seconds late (series shifted)."""
    m = case["metrics"].copy()
    services = sorted({c.rsplit("_", 1)[0] for c in _metric_cols(m)})
    k = max(1, int(round(DELAYED_SHARE * len(services))))
    late = set(rng.choice(services, size=k, replace=False))
    cols = [c for c in _metric_cols(m) if c.rsplit("_", 1)[0] in late]
    m[cols] = m[cols].shift(DELAY_S)
    return _with(case, metrics=m)


def inject_jitter(case: dict, rng: np.random.Generator) -> dict:
    """The reported incident start is wrong by +-INJECT_JITTER_S seconds."""
    sign = 1 if rng.random() < 0.5 else -1
    return _with(case, inject_time=int(case["inject_time"] + sign * INJECT_JITTER_S))


def red_herring(case: dict, rng: np.random.Generator, decoy: str) -> dict:
    """A false lead on `decoy`: a short CPU burst right after the incident start plus a burst of
    scary error log lines. A naive system blames the decoy; a robust one should not."""
    m = case["metrics"].copy()
    inj = case["inject_time"]
    col = f"{decoy}_cpu"
    if col in m.columns:
        base = float(m.loc[m["time"] < inj, col].quantile(0.95))
        burst = (m["time"] >= inj) & (m["time"] < inj + HERRING_S)
        m.loc[burst, col] = HERRING_FACTOR * max(base, 0.1)
    logs = case["logs"]
    if logs is not None:
        fake = pd.DataFrame({
            "timestamp": np.sort(rng.integers(inj, inj + HERRING_S, HERRING_LOG_LINES)),
            "container_name": decoy,
            "message": "ERROR upstream connection refused, retrying request",
        })
        logs = pd.concat([logs, fake.astype(logs.dtypes.to_dict(), errors="ignore")], ignore_index=True)
    return _with(case, metrics=m, logs=logs)


PERTURBATIONS = {
    "missing_values": missing_values,
    "missing_sources": missing_sources,
    "noisy_metrics": noisy_metrics,
    "outliers": outliers,
    "delayed_telemetry": delayed_telemetry,
    "inject_jitter": inject_jitter,
}
