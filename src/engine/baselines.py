"""Statistical RCA baselines from the RCAEval suite, reimplemented to match RCAEval's code
(`RCAEval/e2e/__init__.py::nsigma`, `RCAEval/e2e/baro.py::baro`, metric-only variants).

v2 (after checking the reference code; v1 had two bugs, see docs/PROGRESS.md):
- the normal (t < inject_time) and anomalous windows are preprocessed separately like RCAEval's
  `preprocess(dataset=...)`: columns that are constant within the window are dropped, and only
  columns surviving in both windows are scored (v1 kept them, so a zero spread became 1 and
  tiny changes produced huge z-scores);
- score of a column = max of the SIGNED z-scores in the anomalous window (v1 used |z|, so
  metrics that dropped, e.g. idle diskio, also scored);
- nsigma: StandardScaler (mean, population std); baro: RobustScaler (median, IQR 25-75);
  a (numerically) zero scale is replaced by 1, as in sklearn; memory is converted to MB first
  like RCAEval's convert_mem_mb (this matters exactly when the scale was replaced by 1).
- known, deliberate difference: RCAEval takes Python's built-in max() of the z array, which
  returns NaN when the first anomalous sample is NaN; we use nanmax.
A service's score is its best column; services are ranked by score, ties by name.
BARO's Bayesian change-point step is not used: inject_time is given (RCAEval protocol).
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _drop_constant(df: pd.DataFrame) -> pd.DataFrame:
    """RCAEval drop_constant: keep columns with at least one value != the first row."""
    return df.loc[:, (df != df.iloc[0]).any()]


def column_scores(metrics: pd.DataFrame, inject_time: int, robust: bool) -> dict[str, float]:
    cols = [c for c in metrics.columns if c != "time"]
    before = metrics["time"] < inject_time
    values = metrics[cols].copy()
    mem = [c for c in cols if c.endswith("_mem")]
    values[mem] = values[mem] / 1e6  # RCAEval convert_mem_mb: matters when a spread of 0 is replaced by 1
    normal = _drop_constant(values.loc[before])
    anomal = _drop_constant(values.loc[~before])
    keep = [c for c in normal.columns if c in anomal.columns]
    normal, anomal = normal[keep], anomal[keep]
    eps = np.finfo(np.float64).eps
    if robust:
        centre = normal.median()
        scale = normal.quantile(0.75) - normal.quantile(0.25)
        constant = scale < 10 * eps  # sklearn _handle_zeros_in_scale
    else:
        centre = normal.mean()
        var = normal.var(ddof=0)
        n = normal.notna().sum()
        constant = var <= n * eps * var + (n * centre.abs() * eps) ** 2  # sklearn _is_constant_feature
        scale = np.sqrt(var)
    scale = scale.where(~constant & scale.notna(), 1.0)
    z = (anomal - centre) / scale
    return {c: float(v) for c, v in z.max(skipna=True).items() if not np.isnan(v)}


def service_scores(metrics: pd.DataFrame, inject_time: int, robust: bool) -> dict[str, float]:
    out: dict[str, float] = {}
    for col, v in column_scores(metrics, inject_time, robust).items():
        if "_" not in col:
            continue
        s = col.rsplit("_", 1)[0]
        out[s] = max(out.get(s, -np.inf), v)
    return out


def rank_services(metrics: pd.DataFrame, inject_time: int, candidates: list[str], method: str) -> list[str]:
    if method not in ("nsigma", "baro"):
        raise ValueError(f"unknown baseline {method!r}")
    scores = service_scores(metrics, inject_time, robust=method == "baro")
    return sorted(candidates, key=lambda s: (-scores.get(s, -np.inf), s))
