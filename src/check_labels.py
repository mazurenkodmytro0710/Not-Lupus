"""Label check: case folders in data/ vs data/cases.parquet, for one or more suites.

Compares system, service, fault, run (from the folder name), inject_time (inject_time.txt),
has_logs / has_traces (file presence), n_metrics / n_timesteps (metrics.parquet metadata).
Reads only file metadata; no rule is run.

Usage: python -m src.check_labels RE3 RE1        (prints counts; details with -v)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
NAME = re.compile(r"^re(?P<suite>[123])(?P<system>[a-z]+)_(?P<service>.+)_(?P<fault>[a-z0-9]+)_(?P<run>\d+)$")


def check_suite(suite: str, labels: pd.DataFrame) -> dict:
    rows = labels[labels["suite"] == suite].set_index("case")
    prefix = suite.lower()
    dirs = {d.name: d for d in DATA.glob(f"{prefix}*") if d.is_dir()}
    mism = []
    for name, d in sorted(dirs.items()):
        if name not in rows.index:
            continue
        r, m = rows.loc[name], NAME.match(name)
        if m is None:
            mism.append((name, "folder_name", name, "unparseable"))
            continue
        disk = {
            "system": m["system"], "service": m["service"], "fault": m["fault"], "run": int(m["run"]),
            "inject_time": int((d / "inject_time.txt").read_text().strip()) if (d / "inject_time.txt").exists() else None,
            "has_logs": (d / "logs.parquet").exists(), "has_traces": (d / "traces.parquet").exists(),
        }
        if (d / "metrics.parquet").exists():
            md = pq.ParquetFile(d / "metrics.parquet").metadata
            disk["n_metrics"] = md.num_columns - 1
            disk["n_timesteps"] = md.num_rows
        else:
            disk["n_metrics"] = disk["n_timesteps"] = None
        lab = {"system": r["system"], "service": r["root_cause_service"], "fault": r["fault"],
               "run": int(r["repetition"]), "inject_time": int(r["inject_time"]),
               "has_logs": bool(r["has_logs"]), "has_traces": bool(r["has_traces"]),
               "n_metrics": int(r["n_metrics"]), "n_timesteps": int(r["n_timesteps"])}
        mism += [(name, k, disk[k], lab[k]) for k in lab if disk[k] != lab[k]]
    root_cause_files = {}
    for name, d in dirs.items():
        f = d / "root_cause.txt"
        if f.exists():
            root_cause_files[name] = f.read_text().strip()[:200]
    return {
        "suite": suite, "labels": len(rows), "folders": len(dirs),
        "only_in_labels": sorted(set(rows.index) - set(dirs)),
        "only_on_disk": sorted(set(dirs) - set(rows.index)),
        "mismatches": mism, "root_cause_files": root_cause_files,
    }


def main(suites: list[str], verbose: bool) -> int:
    labels = pd.read_parquet(DATA / "cases.parquet")
    bad = 0
    for s in suites:
        res = check_suite(s, labels)
        by_field = pd.Series([m[1] for m in res["mismatches"]], dtype=object).value_counts().to_dict()
        print(f"{s}: labels={res['labels']} folders={res['folders']} only_in_labels={len(res['only_in_labels'])} "
              f"only_on_disk={len(res['only_on_disk'])} mismatches={len(res['mismatches'])} by_field={by_field} "
              f"root_cause.txt files={len(res['root_cause_files'])}")
        if verbose:
            for m in res["mismatches"][:50]:
                print("   ", m)
            for n, t in res["root_cause_files"].items():
                print(f"    root_cause.txt {n}: {t!r}")
        bad += len(res["mismatches"]) + len(res["only_in_labels"]) + len(res["only_on_disk"])
    return bad


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    sys.exit(1 if main(args or ["RE3"], "-v" in sys.argv) else 0)
