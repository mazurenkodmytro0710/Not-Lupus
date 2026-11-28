"""Run the frozen evidence rule and the CPU baseline on eval/cases_holdout.json.

Both methods use the same candidate logic as the dev eval (src/eval.py):
RE2 root-cause services from data/cases.parquet present in the case's metrics.
Writes eval/results_holdout.json with per-case predictions and ground-truth ranks.

Usage: python -m src.eval_holdout
"""

from __future__ import annotations

import json
from pathlib import Path

from src.candidates import load_root_cause_services
from src.eval import accuracy, breakdown, run_case
from src.loader import load_case

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CASES = ROOT / "eval" / "cases_holdout.json"
OUT = ROOT / "eval" / "results_holdout.json"
METHODS = ("cpu", "evidence")


def summarize(results: list[dict]) -> dict:
    ranks = [r["ground_truth_rank"] for r in results]
    return {
        "n_cases": len(results),
        "top1": accuracy(ranks, 1),
        "top3": accuracy(ranks, 3),
        "per_system": breakdown(results, "system"),
        "per_fault": breakdown(results, "fault"),
    }


def main() -> None:
    cases = json.loads(CASES.read_text())
    root_causes = load_root_cause_services()
    results = {m: [] for m in METHODS}
    for i, c in enumerate(cases, 1):
        case = load_case(DATA / c["case_id"])
        gt = c["ground_truth_service"]
        for m in METHODS:
            out = run_case(m, case, root_causes)
            ranking = out.pop("ranking")
            results[m].append({
                "case_id": c["case_id"],
                "system": c["system"],
                "fault": c["fault"],
                "ground_truth_service": gt,
                "prediction": ranking[0] if ranking else None,
                "top3": ranking[:3],
                "ground_truth_rank": ranking.index(gt) + 1 if gt in ranking else None,
                "n_candidates": len(ranking),
                **out,
            })
        if i % 40 == 0:
            print(f"  {i}/{len(cases)}", flush=True)

    summary = {m: summarize(results[m]) for m in METHODS}
    for m in METHODS:
        s = summary[m]
        print(f"Method {m!r} on holdout ({s['n_cases']} cases)")
        print(f"  overall  top-1 {s['top1']:.1%}  top-3 {s['top3']:.1%}")
        for title in ("per_system", "per_fault"):
            for g, v in s[title].items():
                print(f"  {g:<7}  top-1 {v['top1']:.1%}  top-3 {v['top3']:.1%}  (n={v['n']})")

    OUT.write_text(json.dumps({"summary": summary, "cases": results}, indent=2) + "\n")
    print(f"Wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
