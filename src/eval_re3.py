"""Independent check on RE3, as pre-registered in eval/PREREG_RE3.md (incl. Addendum 1).

(a) main:      candidates = all services with a `<service>_cpu` column (no labels), all 90 cases.
(b) secondary: candidates = src/candidates.py (RE2 root-cause services in the metrics),
               only cases whose ground truth is among them (and >= 2 candidates);
               excluded cases are listed.
Methods: rule v3 (main), rule v2 (comparison), highest-mean-CPU baseline (context).
Rules, scoring and thresholds are used unchanged. Each service's evidence does not depend on
the other candidates, so packs are built once over the union of (a) and (b) candidates.
Cases whose metrics mix services of two systems are flagged, not fixed.

Writes eval/results_rule_re3.json. Usage: python -m src.eval_re3
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from src import evidence as ev2
from src import evidence_v3 as ev3
from src.baseline import rank_services_by_cpu
from src.candidates import case_candidates, load_root_cause_services
from src.eval import accuracy
from src.loader import load_case
from src.scoring import rank_by_evidence

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CASES = ROOT / "eval" / "cases_re3.json"
OUT = ROOT / "eval" / "results_rule_re3.json"
METHODS = ("v3", "v2", "cpu")


def cpu_candidates(metrics: pd.DataFrame) -> list[str]:
    return sorted(c[: -len("_cpu")] for c in metrics.columns if c.endswith("_cpu"))


def rank_of(gt: str, ranking: list[str]) -> int | None:
    return ranking.index(gt) + 1 if gt in ranking else None


def run_setting(cands, pack2, pack3, metrics, gt):
    r3 = rank_by_evidence({s: pack3[s] for s in cands})
    r2 = rank_by_evidence({s: pack2[s] for s in cands})
    rc = rank_services_by_cpu(metrics, candidates=set(cands))
    out = {"n_candidates": len(cands)}
    for name, ranking, scored in (("v3", [s for s, _ in r3], r3), ("v2", [s for s, _ in r2], r2), ("cpu", rc, None)):
        out[name] = {"prediction": ranking[0] if ranking else None, "top3": ranking[:3],
                     "rank": rank_of(gt, ranking)}
        if scored is not None:
            info = dict(scored)
            out[name]["top_signal_pred"] = info[ranking[0]]["top_signal"] if ranking else None
            out[name]["top_signal_gt"] = info[gt]["top_signal"] if gt in info else None
    return out


def summarize(rows: list[dict], setting: str) -> dict:
    rs = [r for r in rows if r[setting] is not None]
    res = {"n_cases": len(rs)}
    for m in METHODS:
        ranks = [r[setting][m]["rank"] for r in rs]
        res[m] = {"top1": accuracy(ranks, 1), "top3": accuracy(ranks, 3)}
        for g in ("system", "fault"):
            groups = defaultdict(list)
            for r in rs:
                groups[r[g]].append(r[setting][m]["rank"])
            res[m][f"per_{g}"] = {k: {"n": len(v), "top1": accuracy(v, 1), "top3": accuracy(v, 3)}
                                  for k, v in sorted(groups.items())}
    return res


def main() -> None:
    cases = json.loads(CASES.read_text())
    root_causes = load_root_cause_services()
    labels = pd.read_parquet(DATA / "cases.parquet")
    re2 = labels[labels["suite"] == "RE2"]
    rc_system = dict(zip(re2["root_cause_service"], re2["system"]))

    rows = []
    for i, c in enumerate(cases, 1):
        case = load_case(DATA / c["case_id"])
        m = case["metrics"]
        gt = c["ground_truth_service"]
        cand_a = cpu_candidates(m)
        cand_b = case_candidates(m, root_causes)
        union = sorted(set(cand_a) | set(cand_b))
        pack3 = ev3.evidence_pack(case, union)
        pack2 = ev2.evidence_pack(case, union)
        in_b = gt in cand_b and len(cand_b) >= 2
        unavailable = {s: pack3[s]["logs_unavailable"] for s in cand_a if pack3[s]["logs_unavailable"]}
        rows.append({
            "case_id": c["case_id"], "dataset": c["dataset"], "system": c["system"], "fault": c["fault"],
            "ground_truth_service": gt,
            "mixed_metrics": any(rc_system.get(s) not in (None, c["system"]) for s in cand_b),
            "gt_has_cpu_column": gt in cand_a,
            "a": run_setting(cand_a, pack2, pack3, m, gt),
            "b": run_setting(cand_b, pack2, pack3, m, gt) if in_b else None,
            "b_excluded_reason": None if in_b else
                ("ground truth not among RE2 root-cause candidates" if gt not in cand_b else "fewer than 2 candidates"),
            "logs_unavailable_v3_a": unavailable,
            "gt_logs_unavailable_v3": pack3[gt]["logs_unavailable"] if gt in pack3 else None,
        })
        if i % 10 == 0:
            print(f"  {i}/{len(cases)}", flush=True)

    lu = Counter()
    lu_reason = Counter()
    for r in rows:
        for s, u in r["logs_unavailable_v3_a"].items():
            lu[s] += 1
            lu_reason[u["reason"].split(" coverage")[0] if "coverage" in u["reason"] else u["reason"]] += 1
    summary = {
        "prereg": "eval/PREREG_RE3.md (Addendum 1)",
        "a": summarize(rows, "a"),
        "b": summarize(rows, "b"),
        "b_excluded": [r["case_id"] for r in rows if r["b"] is None],
        "mixed_metrics_cases": [r["case_id"] for r in rows if r["mixed_metrics"]],
        "gt_without_cpu_column": [r["case_id"] for r in rows if not r["gt_has_cpu_column"]],
        "logs_unavailable_v3_a": {
            "cases_with_any": sum(bool(r["logs_unavailable_v3_a"]) for r in rows),
            "service_case_pairs": sum(lu.values()),
            "per_service": dict(lu.most_common()),
            "per_reason": dict(lu_reason.most_common()),
            "cases_where_gt_logs_unavailable": [r["case_id"] for r in rows if r["gt_logs_unavailable_v3"]],
        },
    }
    OUT.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2) + "\n")

    for setting in ("a", "b"):
        s = summary[setting]
        print(f"({setting}) n={s['n_cases']}")
        for m in METHODS:
            x = s[m]
            print(f"   {m:<3} top-1 {x['top1']:.1%}  top-3 {x['top3']:.1%}")
            for g in ("per_system", "per_fault"):
                print("        " + "  ".join(f"{k}(n={v['n']}) {v['top1']:.0%}/{v['top3']:.0%}" for k, v in x[g].items()))
    print("b excluded:", len(summary["b_excluded"]), "| mixed metrics:", summary["mixed_metrics_cases"])
    print("gt without _cpu column:", summary["gt_without_cpu_column"])
    print("logs_unavailable (v3, a):", json.dumps(summary["logs_unavailable_v3_a"], indent=1)[:1500])
    print(f"Wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
