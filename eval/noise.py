"""Robustness table: accuracy of every method under each controlled corruption.

  python eval/noise.py --split dev        # default
  python eval/noise.py --split holdout    # final run only

Corruptions (src/engine/noise.py): missing_values, missing_sources, noisy_metrics, outliers,
delayed_telemetry, inject_jitter, red_herring (+ clean reference). Each case x corruption gets its
own fixed seed (crc32 of "<case_id>:<corruption>"), so the table is reproducible.

Red herring: the decoy is drawn (seeded) from the RE2 root-cause services present in the case,
excluding the true root cause; "fooled" = the method's top-1 is the decoy.
Writes eval/results/noise_<split>.json.
"""

from __future__ import annotations

import argparse
import json
import sys
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.run_all import MODES, candidates_for, cpu_order, load_split, metrics_of, rank_of  # noqa: E402
from src.candidates import load_root_cause_services  # noqa: E402
from src.engine.features import DATA, compute_features  # noqa: E402
from src.engine.investigate import DEFAULT_LAYERS, rank_case  # noqa: E402
from src.engine.noise import PERTURBATIONS, red_herring  # noqa: E402
from src.engine.traces import load_traces  # noqa: E402
from src.loader import load_case  # noqa: E402

CONDITIONS = ["clean", *PERTURBATIONS, "red_herring"]
METHODS = ("cpu", "evidence", "notlupus")


def _task(args: tuple[dict, str, list[str]]) -> dict:
    c, cond, root_causes = args
    rng = np.random.default_rng(zlib.crc32(f"{c['case_id']}:{cond}".encode()))
    case = load_case(DATA / c["case_id"])
    case.pop("ground_truth", None)
    case["traces"] = load_traces(DATA / c["case_id"])
    decoy = None
    if cond == "red_herring":
        present = {x.rsplit("_", 1)[0] for x in case["metrics"].columns if "_" in x}
        pool = sorted((set(root_causes) & present) - {c["ground_truth_service"]})
        decoy = str(rng.choice(pool))
        case = red_herring(case, rng, decoy)
    elif cond != "clean":
        case = PERTURBATIONS[cond](case, rng)
    f = compute_features(case, case.get("traces"))
    out = {"case_id": c["case_id"], "condition": cond, "decoy": decoy, "ranks": {}, "pred": {}}
    for mode in MODES:
        cands = candidates_for(f, mode, set(root_causes))
        r = rank_case(f, cands, DEFAULT_LAYERS)
        for k, order in {"cpu": cpu_order(f, cands), "evidence": r["base"], "notlupus": r["order"]}.items():
            out["ranks"][f"{mode}/{k}"] = rank_of(order, c["ground_truth_service"])
            out["pred"][f"{mode}/{k}"] = order[0]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "holdout"], default="dev")
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    cases = load_split(args.split)
    root_causes = sorted(load_root_cause_services())
    tasks = [(c, cond, root_causes) for cond in CONDITIONS for c in cases]
    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        rows = list(ex.map(_task, tasks))

    table = {}
    for cond in CONDITIONS:
        rs = [r for r in rows if r["condition"] == cond]
        table[cond] = {}
        for key in rs[0]["ranks"]:
            entry = metrics_of([r["ranks"][key] for r in rs])
            if cond == "red_herring":
                entry["fooled"] = sum(r["pred"][key] == r["decoy"] for r in rs) / len(rs)
            table[cond][key] = entry

    print(f"\nRobustness on {args.split} ({len(cases)} cases), top-1 per condition")
    keys = [f"{m}/{k}" for m in MODES for k in METHODS]
    print(f"{'condition':<19}" + "".join(f"{k:>21}" for k in keys))
    for cond in CONDITIONS:
        print(f"{cond:<19}" + "".join(f"{table[cond][k]['top1']:>21.1%}" for k in keys))
    print(f"{'red_herring fooled':<19}" + "".join(f"{table['red_herring'][k]['fooled']:>21.1%}" for k in keys))

    out = ROOT / "eval" / "results" / f"noise_{args.split}.json"
    out.write_text(json.dumps({"split": args.split, "n_cases": len(cases), "layers": DEFAULT_LAYERS.name(),
                               "table": table, "rows": rows}, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
