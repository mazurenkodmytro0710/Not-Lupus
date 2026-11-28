"""Single entry point for the accuracy table.

  python eval/run_all.py --split dev              # dev-30 (tuning allowed here only)
  python eval/run_all.py --split dev --ab         # A/B of every engine layer combination on dev
  python eval/run_all.py --split holdout          # 239 holdout cases (run once, at the end)
  python eval/run_all.py --split re3              # RE3, 90 out-of-distribution cases (code-level faults)

Methods (same features, same candidates):
  cpu       naive baseline: highest mean CPU (src/baseline.py logic)
  nsigma    N-sigma statistical baseline (RCAEval suite, reimplemented: src/engine/baselines.py)
  baro      BARO RobustScorer (RCAEval suite, reimplemented; change-point step skipped)
  evidence  frozen evidence rule from main (src/evidence.py + src/scoring.py)
  notlupus  evidence rule + engine layers (src/engine/rank.py, DEFAULT_LAYERS)

Candidate modes (both always reported):
  all         every service that has metrics in the case (no prior at all)
  restricted  only the 15 services that are ever a root cause in RE2 (data/cases.parquet).
              This is a label-derived prior and is reported for comparability with main only.

Ground truth comes from eval/cases_*.json and is used ONLY to score rankings here.
Writes eval/results/<split>.json (+ <split>_ab.json with --ab).
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.candidates import load_root_cause_services  # noqa: E402
from src.engine.fault_type import infer_fault_type  # noqa: E402
from src.engine.baselines import rank_services  # noqa: E402
from src.engine.features import DATA, case_features  # noqa: E402
from src.engine.investigate import DEFAULT_LAYERS, rank_case  # noqa: E402
from src.engine.rank import Layers  # noqa: E402

SPLITS = {"dev": ROOT / "eval" / "cases_30.json", "holdout": ROOT / "eval" / "cases_holdout.json",
          "re3": ROOT / "eval" / "cases_re3.json"}  # re3: out-of-distribution, frozen engine, no tuning
RE2_FAULTS = {"cpu", "mem", "disk", "socket", "delay", "loss"}
OUT = ROOT / "eval" / "results"
MODES = ("all", "restricted")
METHODS = ("cpu", "nsigma", "baro", "evidence", "notlupus")
BASELINES = ("nsigma", "baro")


def load_split(split: str) -> list[dict]:
    return json.loads(SPLITS[split].read_text(encoding="utf-8"))


def candidates_for(f: dict, mode: str, root_causes: set[str]) -> list[str]:
    return f["services"] if mode == "all" else [s for s in f["services"] if s in root_causes]


def cpu_order(f: dict, cands: list[str]) -> list[str]:
    with_cpu = sorted([s for s in cands if s in f["cpu"] and f["cpu"][s] == f["cpu"][s]],
                      key=lambda s: (-f["cpu"][s], s))
    return with_cpu + sorted(s for s in cands if s not in with_cpu)


def rank_of(order: list[str], gt: str) -> int | None:
    return order.index(gt) + 1 if gt in order else None


def metrics_of(ranks: list[int | None]) -> dict:
    n = len(ranks)
    return {"n": n,
            "top1": sum(r == 1 for r in ranks) / n if n else 0.0,
            "top3": sum(r is not None and r <= 3 for r in ranks) / n if n else 0.0,
            "mrr": sum(1 / r for r in ranks if r) / n if n else 0.0}


def summarize(rows: list[dict], key: str = "rank") -> dict:
    out = {"overall": metrics_of([r[key] for r in rows])}
    for g in ("system", "fault"):
        groups = defaultdict(list)
        for r in rows:
            groups[r[g]].append(r[key])
        out[f"per_{g}"] = {k: metrics_of(v) for k, v in sorted(groups.items())}
    return out


def _features(case_id: str) -> dict:
    return case_features(case_id)


def load_features(cases: list[dict], workers: int) -> dict[str, dict]:
    ids = [c["case_id"] for c in cases]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return dict(zip(ids, ex.map(_features, ids)))


def _baseline_orders(args: tuple[str, int, list[str]]) -> dict[str, list[str]]:
    """Full-service ranking per baseline; candidate filtering happens later (order is preserved)."""
    case_id, inject_time, services = args
    import pandas as pd
    metrics = pd.read_parquet(DATA / case_id / "metrics.parquet")
    return {b: rank_services(metrics, inject_time, services, b) for b in BASELINES}


def load_baselines(cases: list[dict], feats: dict, workers: int) -> dict[str, dict]:
    ids = [c["case_id"] for c in cases]
    args = [(i, feats[i]["inject_time"], feats[i]["services"]) for i in ids]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return dict(zip(ids, ex.map(_baseline_orders, args)))


def evaluate(cases: list[dict], feats: dict, root_causes: set[str], layers: Layers, bases: dict) -> dict:
    rows = {(m, k): [] for m in MODES for k in METHODS}
    for c in cases:
        f, gt = feats[c["case_id"]], c["ground_truth_service"]
        meta = {"case_id": c["case_id"], "system": c["system"], "fault": c["fault"], "ground_truth": gt}
        for mode in MODES:
            cands = candidates_for(f, mode, root_causes)
            r = rank_case(f, cands, layers)
            keep = set(cands)
            orders = {"cpu": cpu_order(f, cands),
                      **{b: [s for s in bases[c["case_id"]][b] if s in keep] for b in BASELINES},
                      "evidence": r["base"], "notlupus": r["order"]}
            for k, order in orders.items():
                row = {**meta, "rank": rank_of(order, gt), "prediction": order[0], "top3": order[:3],
                       "n_candidates": len(order)}
                if k == "notlupus":
                    ftype = infer_fault_type(order[0], f["pack"][order[0]])[0]
                    row |= {"fault_pred": ftype,
                            "fault_ok": (ftype == c["fault"]) if c["fault"] in RE2_FAULTS else None,
                            "gt_in_candidates": gt in cands,
                            "obvious": orders["cpu"][0], "layer_log": r["log"]}
                rows[(mode, k)].append(row)
    return rows


def anti_bias(rows: list[dict]) -> dict:
    """How often the obvious suspect was correctly kept / correctly rejected."""
    acc = [r for r in rows if r["obvious"] == r["prediction"]]
    rej = [r for r in rows if r["obvious"] != r["prediction"]]
    return {"n": len(rows),
            "obvious_suspect_correct": sum(r["obvious"] == r["ground_truth"] for r in rows),
            "accepted": len(acc), "accepted_correctly": sum(r["prediction"] == r["ground_truth"] for r in acc),
            "rejected": len(rej), "rejected_correctly": sum(r["obvious"] != r["ground_truth"] for r in rej),
            "rejected_and_found_true_cause": sum(r["prediction"] == r["ground_truth"] for r in rej)}


def report(rows: dict, layers: Layers) -> dict:
    res = {"layers": layers.name(), "modes": {}}
    for mode in MODES:
        res["modes"][mode] = {k: summarize(rows[(mode, k)]) for k in METHODS}
        nl = rows[(mode, "notlupus")]
        scored = [r for r in nl if r["fault_ok"] is not None]
        res["modes"][mode]["fault_type_accuracy"] = sum(r["fault_ok"] for r in scored) / len(scored) if scored else None
        res["modes"][mode]["anti_bias"] = anti_bias(nl)
        res["modes"][mode]["gt_not_in_candidates"] = sum(not r["gt_in_candidates"] for r in nl)
    return res


def print_table(res: dict, title: str) -> None:
    print(f"\n== {title}  (engine layers: {res['layers']})")
    print(f"{'mode':<11}{'method':<10}{'top1':>7}{'top3':>7}{'MRR':>7}   per fault top1 | per system top1")
    for mode, block in res["modes"].items():
        for k in METHODS:
            s = block[k]
            o = s["overall"]
            pf = " ".join(f"{f}:{v['top1']:.0%}" for f, v in s["per_fault"].items())
            ps = " ".join(f"{f}:{v['top1']:.0%}" for f, v in s["per_system"].items())
            print(f"{mode:<11}{k:<10}{o['top1']:>7.1%}{o['top3']:>7.1%}{o['mrr']:>7.3f}   {pf} | {ps}")
        fta = block["fault_type_accuracy"]
        print(f"{'':<11}fault-type accuracy (notlupus): {'n/a' if fta is None else f'{fta:.1%}'}   "
              f"true service not a candidate: {block['gt_not_in_candidates']}   anti-bias: {block['anti_bias']}")


def run_ab(split: str, cases: list[dict], feats: dict, root_causes: set[str], bases: dict) -> None:
    ab = []
    for c, v, t, o in itertools.product([False, True], repeat=4):
        layers = Layers(corroborate=c, victim=v, trace_promote=t, onset=o)
        res = report(evaluate(cases, feats, root_causes, layers, bases), layers)
        ab.append({"layers": layers.name(), **{m: res["modes"][m]["notlupus"]["overall"] for m in MODES}})
    print(f"\nA/B on {split} ({len(cases)} cases): notlupus overall per layer set")
    for a in ab:
        print(f"  {a['layers']:<8} " + "  ".join(
            f"{m}: top1 {a[m]['top1']:.1%} top3 {a[m]['top3']:.1%} MRR {a[m]['mrr']:.3f}" for m in MODES))
    (OUT / f"{split}_ab.json").write_text(json.dumps(ab, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=list(SPLITS), default="dev")
    ap.add_argument("--ab", action="store_true", help="A/B every layer combination")
    ap.add_argument("--workers", type=int, default=2)  # low default: 7.7 GB RAM machines get the job killed at 6
    args = ap.parse_args()

    cases = load_split(args.split)
    feats = load_features(cases, args.workers)
    bases = load_baselines(cases, feats, args.workers)
    root_causes = load_root_cause_services()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.ab:
        run_ab(args.split, cases, feats, root_causes, bases)

    rows = evaluate(cases, feats, root_causes, DEFAULT_LAYERS, bases)
    res = report(rows, DEFAULT_LAYERS)
    print_table(res, f"{args.split} ({len(cases)} cases)")
    out = {"split": args.split, "n_cases": len(cases), "summary": res,
           "cases": {f"{m}/{k}": rows[(m, k)] for m in MODES for k in METHODS}}
    (OUT / f"{args.split}.json").write_text(json.dumps(out, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"Wrote {(OUT / f'{args.split}.json').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
