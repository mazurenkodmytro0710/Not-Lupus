"""Evaluate a ranking method on eval/cases_30.json.

Methods
  cpu_all   highest mean CPU over all `<service>_cpu` columns -> eval/results_baseline_all_cpu.json
  cpu       highest mean CPU, candidates restricted to RE2 root-cause services
            from data/cases.parquet                         -> eval/results_baseline.json
  evidence  evidence pack (src/evidence.py) ranked by src/scoring.py,
            same candidate restriction                      -> eval/results_evidence.json

Prints top-1 / top-3 overall, per system and per fault type.

Usage: python -m src.eval [cpu_all|cpu|evidence]   (default: cpu)
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

from src.baseline import rank_services_by_cpu
from src.candidates import case_candidates, load_root_cause_services
from src.evidence import evidence_pack
from src.loader import load_case
from src.scoring import rank_by_evidence

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CASES = ROOT / "eval" / "cases_30.json"
OUTPUTS = {
    "cpu_all": ROOT / "eval" / "results_baseline_all_cpu.json",
    "cpu": ROOT / "eval" / "results_baseline.json",
    "evidence": ROOT / "eval" / "results_evidence.json",
}


def accuracy(ranks: list[int | None], k: int) -> float:
    return sum(1 for r in ranks if r is not None and r <= k) / len(ranks) if ranks else 0.0


def breakdown(results: list[dict], key: str) -> dict:
    groups = defaultdict(list)
    for r in results:
        groups[r[key]].append(r["ground_truth_rank"])
    return {g: {"n": len(rk), "top1": accuracy(rk, 1), "top3": accuracy(rk, 3)} for g, rk in sorted(groups.items())}


def run_case(method: str, case: dict, root_causes: set[str]) -> dict:
    if method == "cpu_all":
        return {"ranking": rank_services_by_cpu(case["metrics"])}
    if method == "cpu":
        return {"ranking": rank_services_by_cpu(case["metrics"], candidates=root_causes)}
    pack = evidence_pack(case, case_candidates(case["metrics"], root_causes))
    ranked = rank_by_evidence(pack)
    return {
        "ranking": [s for s, _ in ranked],
        "scores": {s: info for s, info in ranked},
        "missing_metrics": {s: ev["missing_metrics"] for s, ev in pack.items() if ev["missing_metrics"]},
        "no_logs": [s for s, ev in pack.items() if ev["logs"] is None],
    }


def main(method: str) -> None:
    cases = json.loads(CASES.read_text())
    root_causes = load_root_cause_services()
    results = []
    for c in cases:
        case = load_case(DATA / c["case_id"])
        out = run_case(method, case, root_causes)
        ranking = out.pop("ranking")
        gt = c["ground_truth_service"]
        results.append({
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

    ranks = [r["ground_truth_rank"] for r in results]
    summary = {
        "method": method,
        "n_cases": len(results),
        "top1": accuracy(ranks, 1),
        "top3": accuracy(ranks, 3),
        "per_system": breakdown(results, "system"),
        "per_fault": breakdown(results, "fault"),
    }

    print(f"Method {method!r} on {summary['n_cases']} cases")
    print(f"  overall  top-1 {summary['top1']:.1%}  top-3 {summary['top3']:.1%}")
    for title in ("per_system", "per_fault"):
        for g, m in summary[title].items():
            print(f"  {g:<7}  top-1 {m['top1']:.1%}  top-3 {m['top3']:.1%}  (n={m['n']})")

    out_path = OUTPUTS[method]
    out_path.write_text(json.dumps({"summary": summary, "cases": results}, indent=2) + "\n")
    print(f"Wrote {out_path.relative_to(ROOT)}")


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "cpu"
    if arg not in OUTPUTS:
        sys.exit(f"Unknown method {arg!r}; choose from {list(OUTPUTS)}")
    main(arg)
