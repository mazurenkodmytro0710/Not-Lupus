"""Statistical RCA baselines from the RCAEval suite, REIMPLEMENTED here (not imported from RCAEval).

- nsigma: every metric column is standardised with the mean / std of the pre-incident window;
  a service's score is the largest |z| of any of its metrics in the post-incident window.
- baro:   BARO's RobustScorer (Pham et al., "BARO", FSE 2024): same, but with median / IQR of the
  pre-incident window (sklearn RobustScaler semantics: a zero spread is replaced by 1).
  BARO's Bayesian change-point step is skipped because inject_time is given (RCAEval protocol).

Both rank services by score, ties by name. They use metrics only.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _scores(metrics: pd.DataFrame, inject_time: int, robust: bool) -> dict[str, float]:
    before = metrics["time"] < inject_time
    cols = [c for c in metrics.columns if c != "time" and "_" in c]
    normal = metrics.loc[before, cols]
    anomal = metrics.loc[~before, cols]
    if robust:
        centre = normal.median()
        spread = normal.quantile(0.75) - normal.quantile(0.25)
    else:
        centre = normal.mean()
        spread = normal.std()
    spread = spread.where((spread > 0) & spread.notna(), 1.0)
    z = ((anomal - centre) / spread).abs().max(skipna=True)
    out: dict[str, float] = {}
    for col, v in z.items():
        s = col.rsplit("_", 1)[0]
        if not np.isnan(v):
            out[s] = max(out.get(s, 0.0), float(v))
    return out


def rank_services(metrics: pd.DataFrame, inject_time: int, candidates: list[str], method: str) -> list[str]:
    if method not in ("nsigma", "baro"):
        raise ValueError(f"unknown baseline {method!r}")
    scores = _scores(metrics, inject_time, robust=method == "baro")
    return sorted(candidates, key=lambda s: (-scores.get(s, -1.0), s))
