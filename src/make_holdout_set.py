"""Build eval/cases_holdout.json: every RE2 case not in eval/cases_30.json.

Same fields and the same eligibility rule as the dev set (src/make_eval_set.py):
a case needs metrics.parquet and logs.parquet. Ineligible cases are listed as
skipped with the reason.

Usage: python -m src.make_holdout_set
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from src.make_eval_set import DATA, REQUIRED_FILES, ROOT

DEV = ROOT / "eval" / "cases_30.json"
OUT = ROOT / "eval" / "cases_holdout.json"


def build() -> tuple[list[dict], list[dict]]:
    labels = pd.read_parquet(DATA / "cases.parquet")
    re2 = labels[labels["suite"] == "RE2"].sort_values("case")
    dev_ids = {c["case_id"] for c in json.loads(DEV.read_text())}

    cases, skipped = [], []
    for _, row in re2.iterrows():
        case_id = row["case"]
        if case_id in dev_ids:
            continue
        missing = [f for f in REQUIRED_FILES if not (DATA / case_id / f).exists()]
        if missing:
            skipped.append({"case_id": case_id, "reason": f"missing {', '.join(missing)}"})
            continue
        cases.append({
            "case_id": case_id,
            "system": row["system"],
            "service": row["root_cause_service"],
            "fault": row["fault"],
            "ground_truth_service": row["root_cause_service"],
        })
    return cases, skipped


def main() -> None:
    cases, skipped = build()
    OUT.write_text(json.dumps(cases, indent=2) + "\n")
    print(f"Wrote {len(cases)} cases to {OUT.relative_to(ROOT)}; skipped {len(skipped)}")
    for s in skipped:
        print(f"  skipped {s['case_id']}: {s['reason']}")


if __name__ == "__main__":
    main()
