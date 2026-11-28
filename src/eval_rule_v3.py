"""Compare evidence rule v2 (src/evidence.py) and v3 (src/evidence_v3.py) on the dev-30 set ONLY.

No RE2 holdout case is read here. Scoring is src/scoring.py for both versions; candidates
are src/candidates.py for both.

Stop criterion, fixed before the first run: a case is "unexpected" if
  (a) the ground-truth rank moves by more than 2 positions, or
  (b) the rank changes although neither fix touched that case, i.e. no candidate's
      top signal is a log template in v2 or v3 and no candidate got logs_unavailable
      with a reason other than "no log rows for this service" / "case has no logs.parquet".
If any case is unexpected, the script prints STOP and exits with status 2 (results are
still written for inspection).

Writes eval/results_rule_v3_dev30.json.
Usage: python -m src.eval_rule_v3
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

from src import evidence as ev2
from src import evidence_v3 as ev3
from src.candidates import case_candidates, load_root_cause_services
from src.eval import accuracy
from src.loader import load_case
from src.scoring import rank_by_evidence

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DEV = ROOT / "eval" / "cases_30.json"
OUT = ROOT / "eval" / "results_rule_v3_dev30.json"
ALWAYS_ZERO = {"no log rows for this service", "case has no logs.parquet"}  # log signal was 0 in v2 too


def rank_of(gt, ranked):
    names = [s for s, _ in ranked]
    return names.index(gt) + 1 if gt in names else None


def summarize(rows, key):
    out = {"top1": accuracy([r[key] for r in rows], 1), "top3": accuracy([r[key] for r in rows], 3)}
    for g in ("system", "fault"):
        groups = defaultdict(list)
        for r in rows:
            groups[r[g]].append(r[key])
        out[f"per_{g}"] = {k: {"n": len(v), "top1": accuracy(v, 1), "top3": accuracy(v, 3)}
                           for k, v in sorted(groups.items())}
    return out


def main() -> None:
    cases = json.loads(DEV.read_text())
    root_causes = load_root_cause_services()
    rows = []
    for c in cases:
        case = load_case(DATA / c["case_id"])
        cands = case_candidates(case["metrics"], root_causes)
        r2 = rank_by_evidence(ev2.evidence_pack(case, cands))
        p3 = ev3.evidence_pack(case, cands)
        r3 = rank_by_evidence(p3)
        gt = c["ground_truth_service"]
        unavailable = {s: e["logs_unavailable"] for s, e in p3.items() if e["logs_unavailable"]}
        touched = (any((info["top_signal"] or "").startswith("log:") for _, info in r2 + r3)
                   or any(u["reason"] not in ALWAYS_ZERO for u in unavailable.values()))
        k2, k3 = rank_of(gt, r2), rank_of(gt, r3)
        rows.append({
            "case_id": c["case_id"], "system": c["system"], "fault": c["fault"], "ground_truth_service": gt,
            "v2": {"prediction": r2[0][0], "rank": k2, "scores": {s: i for s, i in r2}},
            "v3": {"prediction": r3[0][0], "rank": k3, "scores": {s: i for s, i in r3}},
            "logs_unavailable_v3": unavailable,
            "rank_v2": k2, "rank_v3": k3,
            "changed": (k2 != k3) or (r2[0][0] != r3[0][0]),
            "fix_touched_case": touched,
            "unexpected": (k2 is not None and k3 is not None and abs(k2 - k3) > 2) or ((k2 != k3) and not touched),
        })

    summary = {"set": "dev30", "v2": summarize(rows, "rank_v2"), "v3": summarize(rows, "rank_v3"),
               "changed_cases": [r["case_id"] for r in rows if r["changed"]],
               "unexpected_cases": [r["case_id"] for r in rows if r["unexpected"]],
               "log_coverage_min": ev3.LOG_COVERAGE_MIN}
    OUT.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2) + "\n")

    for v in ("v2", "v3"):
        s = summary[v]
        print(f"{v}: top-1 {s['top1']:.1%}  top-3 {s['top3']:.1%}")
        for g in ("per_system", "per_fault"):
            print("   " + "  ".join(f"{k} {x['top1']:.0%}/{x['top3']:.0%}" for k, x in s[g].items()))
    print("changed:")
    for r in rows:
        if r["changed"]:
            print(f"  {r['case_id']:<36} rank {r['rank_v2']} -> {r['rank_v3']}  pred {r['v2']['prediction']} -> "
                  f"{r['v3']['prediction']}  touched={r['fix_touched_case']}")
    print("logs_unavailable (v3, beyond 'no rows'):")
    for r in rows:
        for s, u in r["logs_unavailable_v3"].items():
            if u["reason"] not in ALWAYS_ZERO:
                print(f"  {r['case_id']:<36} {s}: {u['reason']}")
    print(f"Wrote {OUT.relative_to(ROOT)}")
    if summary["unexpected_cases"]:
        print("STOP: unexpected changes in", summary["unexpected_cases"])
        sys.exit(2)


if __name__ == "__main__":
    main()
