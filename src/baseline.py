""""Obvious suspect" baseline: blame the service with the highest mean CPU.

Ranking rule:
- Candidates are all metrics columns named ``<service>_cpu``; the service name
  is the column name without the ``_cpu`` suffix. This includes infra
  containers (e.g. ``redis``, ``carts-db``, ``ts-auth-mongo``).
- Score = mean of the column over the whole metrics window.
- NaN rule: NaN values are ignored (``skipna``), so the mean uses only the
  non-NaN samples. A column that is entirely NaN has no score and is ranked
  last (after every service with a score).
- Sort by score descending; ties are broken by service name ascending, so the
  ranking is deterministic.
- Optional candidate restriction: if `candidates` is given, only `<service>_cpu`
  columns whose service is in `candidates` are ranked (see src/candidates.py,
  which derives the 15 RE2 root-cause services from data/cases.parquet).
"""

from __future__ import annotations

from collections.abc import Collection

import pandas as pd

CPU_SUFFIX = "_cpu"


def rank_services_by_cpu(metrics: pd.DataFrame, candidates: Collection[str] | None = None) -> list[str]:
    """Return service names ordered from most to least suspicious."""
    cpu_cols = [c for c in metrics.columns if c.endswith(CPU_SUFFIX)]
    if candidates is not None:
        cpu_cols = [c for c in cpu_cols if c[: -len(CPU_SUFFIX)] in candidates]
    means = metrics[cpu_cols].mean(skipna=True)
    scores = pd.DataFrame({
        "service": [c[: -len(CPU_SUFFIX)] for c in cpu_cols],
        "score": means.to_numpy(),
    })
    scores = scores.sort_values(
        ["score", "service"], ascending=[False, True], na_position="last", kind="mergesort"
    )
    return scores["service"].tolist()


def predict(metrics: pd.DataFrame) -> str | None:
    """Top-1 prediction, or None if there are no CPU columns."""
    ranking = rank_services_by_cpu(metrics)
    return ranking[0] if ranking else None
