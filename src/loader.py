"""Read one RCAEval RE2 case from disk. Reading only, no processing.

A case directory looks like ``data/re2ob_checkoutservice_cpu_1/`` and contains:

- ``metrics.parquet``  (always): ``time`` (unix s) + ``<service>_<metric>`` columns
- ``logs.parquet``     (missing in some cases): ``timestamp``, ``container_name``, ``message``
- ``traces.parquet``   (missing for all re2ss cases): span table
- ``inject_time.txt``  (always): unix timestamp of fault injection

There is no explicit label file in the case. RCAEval encodes the injected
root cause in the directory name: ``re2<system>_<service>_<fault>_<run>``.
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

# re2ob = Online Boutique, re2ss = Sock Shop, re2tt = Train Ticket.
# Service names may contain hyphens (e.g. ts-auth-service).
_CASE_NAME = re.compile(r"^re2(?P<system>[a-z]+)_(?P<service>.+)_(?P<fault>[a-z]+)_(?P<run>\d+)$")


def _read_parquet_if_exists(path: Path) -> pd.DataFrame | None:
    return pd.read_parquet(path) if path.exists() else None


def load_case(case_dir: str | Path, with_traces: bool = False) -> dict:
    """Load one RE2 case.

    Returns a dict with keys:
      case_id      -- directory name
      metrics      -- DataFrame
      logs         -- DataFrame, or None if the case has no logs.parquet
      traces       -- DataFrame, or None (only read when with_traces=True; files are large)
      inject_time  -- int, unix seconds
      ground_truth -- {"system", "service", "fault", "run", "source"} taken from the
                      directory name, or None if the name does not match the pattern
    """
    case_dir = Path(case_dir)
    if not case_dir.is_dir():
        raise FileNotFoundError(f"Case directory not found: {case_dir}")

    match = _CASE_NAME.match(case_dir.name)
    ground_truth = None
    if match:
        ground_truth = {
            "system": match["system"],
            "service": match["service"],
            "fault": match["fault"],
            "run": int(match["run"]),
            "source": "case_dir_name",
        }

    return {
        "case_id": case_dir.name,
        "metrics": pd.read_parquet(case_dir / "metrics.parquet"),
        "logs": _read_parquet_if_exists(case_dir / "logs.parquet"),
        "traces": _read_parquet_if_exists(case_dir / "traces.parquet") if with_traces else None,
        "inject_time": int((case_dir / "inject_time.txt").read_text().strip()),
        "ground_truth": ground_truth,
    }
