"""Candidate root-cause services, derived from data/cases.parquet (RE2 rows)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CASES_PARQUET = ROOT / "data" / "cases.parquet"


def load_root_cause_services(path: Path = CASES_PARQUET) -> set[str]:
    """All distinct `root_cause_service` values of the RE2 suite."""
    labels = pd.read_parquet(path, columns=["suite", "root_cause_service"])
    return set(labels.loc[labels["suite"] == "RE2", "root_cause_service"])


def services_in_metrics(metrics: pd.DataFrame) -> set[str]:
    """Service names that have at least one `<service>_<metric>` column."""
    return {c.rsplit("_", 1)[0] for c in metrics.columns if "_" in c}


def case_candidates(metrics: pd.DataFrame, root_causes: set[str]) -> list[str]:
    """Root-cause services that actually appear in this case's metrics."""
    return sorted(root_causes & services_in_metrics(metrics))
