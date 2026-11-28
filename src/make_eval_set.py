"""Build eval/cases_30.json: 30 balanced RE2 cases with metrics + logs.

Labels come from data/cases.parquet (HF dataset phamquiluan/RCAEval).

Balance (deterministic, no randomness):
- 10 cases per system (ob, ss, tt);
- each of the 5 root-cause services per system appears exactly twice;
- each of the 6 fault types appears exactly 5 times overall.
The run number (1-3) rotates per slot; if that run lacks a required file,
the next run of the same (service, fault) is taken.

Usage: python -m src.make_eval_set
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "eval" / "cases_30.json"

SYSTEMS = ["ob", "ss", "tt"]
FAULTS = ["cpu", "delay", "disk", "loss", "mem", "socket"]
REQUIRED_FILES = ("metrics.parquet", "logs.parquet")


def is_eligible(case_id: str) -> bool:
    return all((DATA / case_id / f).exists() for f in REQUIRED_FILES)


def build() -> list[dict]:
    labels = pd.read_parquet(DATA / "cases.parquet")
    re2 = labels[labels["suite"] == "RE2"].set_index("case")

    selected = []
    slot = 0
    for i, system in enumerate(SYSTEMS):
        services = sorted(re2.loc[re2["system"] == system, "root_cause_service"].unique())
        offset = 4 * i  # 0, 4, 2 (mod 6): spreads the 6 faults evenly over 3 systems
        for j, service in enumerate(services):
            for k in range(2):
                fault = FAULTS[(2 * j + k + offset) % len(FAULTS)]
                runs = [(slot + r) % 3 + 1 for r in range(3)]
                slot += 1
                for run in runs:
                    case_id = f"re2{system}_{service}_{fault}_{run}"
                    if case_id in re2.index and is_eligible(case_id):
                        break
                else:
                    raise RuntimeError(f"No eligible run for {system}/{service}/{fault}")
                row = re2.loc[case_id]
                selected.append({
                    "case_id": case_id,
                    "system": row["system"],
                    "service": service,
                    "fault": row["fault"],
                    "ground_truth_service": row["root_cause_service"],
                })
    return selected


def main() -> None:
    cases = build()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(cases, indent=2) + "\n")
    print(f"Wrote {len(cases)} cases to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
