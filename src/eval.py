"""Run the CPU baseline on eval/cases_30.json and report accuracy.

Prints top-1 / top-3 accuracy overall and per system, and writes
eval/results_baseline.json with per-case predictions and the ground-truth rank.

Usage: python -m src.eval
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from src.baseline import rank_services_by_cpu
from src.loader import load_case

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CASES = ROOT / "eval" / "cases_30.json"
OUT = ROOT / "eval" / "results_baseline.json"


def accuracy(ranks: list[int | None], k: int) -> float:
    return sum(1 for r in ranks if r is not None and r <= k) / len(ranks) if ranks else 0.0


def main() -> None:
    cases = json.loads(CASES.read_text())
    results = []
    for c in cases:
        case = load_case(DATA / c["case_id"])
        ranking = rank_services_by_cpu(case["metrics"])
        gt = c["ground_truth_service"]
        gt_rank = ranking.index(gt) + 1 if gt in ranking else None
        results.append({
            "case_id": c["case_id"],
            "system": c["system"],
            "fault": c["fault"],
            "ground_truth_service": gt,
            "prediction": ranking[0] if ranking else None,
            "top3": ranking[:3],
            "ground_truth_rank": gt_rank,
            "n_candidates": len(ranking),
        })

    by_system = defaultdict(list)
    for r in results:
        by_system[r["system"]].append(r["ground_truth_rank"])
    all_ranks = [r["ground_truth_rank"] for r in results]

    summary = {
        "n_cases": len(results),
        "top1": accuracy(all_ranks, 1),
        "top3": accuracy(all_ranks, 3),
        "per_system": {
            s: {"n": len(rk), "top1": accuracy(rk, 1), "top3": accuracy(rk, 3)}
            for s, rk in sorted(by_system.items())
        },
    }

    print(f"Baseline (max mean CPU) on {summary['n_cases']} cases")
    print(f"  overall  top-1 {summary['top1']:.1%}  top-3 {summary['top3']:.1%}")
    for s, m in summary["per_system"].items():
        print(f"  {s:<7}  top-1 {m['top1']:.1%}  top-3 {m['top3']:.1%}  (n={m['n']})")

    OUT.write_text(json.dumps({"summary": summary, "cases": results}, indent=2) + "\n")
    print(f"Wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
