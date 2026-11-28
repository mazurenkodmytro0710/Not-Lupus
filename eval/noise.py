"""Robustness table: accuracy of every method under controlled corruption, at two severity levels.

  python eval/noise.py --split dev                        # default: all conditions, both levels
  python eval/noise.py --split holdout --workers 1        # low memory: one case at a time, in-process
  python eval/noise.py --split holdout --conditions red_herring inject_jitter   # run a subset
  python eval/noise.py --split holdout --aggregate-only   # rebuild the table from the checkpoint

Conditions (src/engine/noise.py): clean, missing_values, missing_sources, noisy_metrics, outliers,
delayed_telemetry, inject_jitter, red_herring; each at level "mild" (session 1 parameters) and
"severe" (fixed before any severe run; missing_sources has no severity). Seeds: crc32 of
"<case_id>:<condition>" for mild (identical to session 1) and "<case_id>:<condition>:severe".

Speed / memory: metric-only corruptions reuse the cached log and trace features
(src/engine/refeature.py, equality-tested); only inject_jitter needs a full recompute.
Every finished task is appended to eval/results/noise_<split>.jsonl and skipped on restart.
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
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from eval.run_all import MODES, candidates_for, cpu_order, load_split, metrics_of, rank_of  # noqa: E402
from src.candidates import load_root_cause_services  # noqa: E402
from src.engine import noise, refeature  # noqa: E402
from src.engine.features import DATA, case_features, compute_features  # noqa: E402
from src.engine.investigate import DEFAULT_LAYERS, rank_case  # noqa: E402
from src.engine.traces import load_traces  # noqa: E402
from src.loader import load_case  # noqa: E402

METHODS = ("cpu", "evidence", "notlupus")
METRIC_ONLY = ("missing_values", "noisy_metrics", "outliers", "delayed_telemetry")
SEVERE_CONDITIONS = (*METRIC_ONLY, "inject_jitter", "red_herring")
ALL_CONDITIONS = ("clean", "missing_values", "missing_sources", "noisy_metrics", "outliers",
                  "delayed_telemetry", "inject_jitter", "red_herring")


def task_list(cases: list[dict], conditions: list[str]) -> list[tuple[str, str]]:
    keys = []
    for cond in conditions:
        levels = ["mild"] + (["severe"] if cond in SEVERE_CONDITIONS else [])
        if cond == "clean":
            levels = ["none"]
        keys += [(cond, lv) for lv in levels]
    return [(c["case_id"], cond, lv) for cond, lv in keys for c in cases]


def _rng(case_id: str, cond: str, level: str) -> np.random.Generator:
    tag = f"{case_id}:{cond}" + (":severe" if level == "severe" else "")
    return np.random.default_rng(zlib.crc32(tag.encode()))


def _metrics_case(case_id: str, f: dict) -> dict:
    m = pd.read_parquet(DATA / case_id / "metrics.parquet")
    return {"case_id": case_id, "metrics": m, "logs": None, "traces": None, "inject_time": f["inject_time"]}


def corrupted_features(case_id: str, cond: str, level: str, gt: str, root_causes: list[str]) -> tuple[dict, str | None]:
    f = case_features(case_id)
    if cond == "clean":
        return f, None
    p, rng = noise.LEVELS["severe" if level == "severe" else "mild"], _rng(case_id, cond, level)
    if cond == "missing_sources":
        return refeature.without_sources(f), None
    if cond in METRIC_ONLY:
        return refeature.with_metrics(f, noise.PERTURBATIONS[cond](_metrics_case(case_id, f), rng, p)["metrics"]), None
    if cond == "red_herring":
        case = load_case(DATA / case_id)
        case.pop("ground_truth", None)
        present = set(f["services"])
        decoy = str(rng.choice(sorted((set(root_causes) & present) - {gt})))
        bad = noise.red_herring(case, rng, decoy, p)
        return refeature.with_decoy_logs(f, bad["metrics"], bad["logs"], decoy), decoy
    if cond == "inject_jitter":
        case = load_case(DATA / case_id)
        case.pop("ground_truth", None)
        bad = noise.inject_jitter(case, rng, p)
        return compute_features(bad, load_traces(DATA / case_id)), None
    raise ValueError(cond)


def run_task(args: tuple) -> dict:
    case_id, cond, level, gt, root_causes = args
    f, decoy = corrupted_features(case_id, cond, level, gt, root_causes)
    out = {"case_id": case_id, "condition": cond, "level": level, "decoy": decoy, "ranks": {}, "pred": {}}
    for mode in MODES:
        cands = candidates_for(f, mode, set(root_causes))
        r = rank_case(f, cands, DEFAULT_LAYERS)
        for k, order in {"cpu": cpu_order(f, cands), "evidence": r["base"], "notlupus": r["order"]}.items():
            out["ranks"][f"{mode}/{k}"] = rank_of(order, gt)
            out["pred"][f"{mode}/{k}"] = order[0]
    return out


def table_key(cond: str, level: str) -> str:
    return f"{cond}@severe" if level == "severe" else cond


def aggregate(rows: list[dict]) -> dict:
    table = {}
    for key in dict.fromkeys(table_key(r["condition"], r["level"]) for r in rows):
        rs = [r for r in rows if table_key(r["condition"], r["level"]) == key]
        table[key] = {}
        for m in rs[0]["ranks"]:
            entry = metrics_of([r["ranks"][m] for r in rs])
            if rs[0]["condition"] == "red_herring":
                entry["fooled"] = sum(r["pred"][m] == r["decoy"] for r in rs) / len(rs)
            table[key][m] = entry
    order = [table_key(c, lv) for c in ALL_CONDITIONS for lv in ("none", "mild", "severe")]
    return {k: table[k] for k in order if k in table}


def print_table(table: dict, split: str, n: int) -> None:
    keys = [f"{m}/{k}" for m in MODES for k in METHODS]
    print(f"\nRobustness on {split} ({n} cases), top-1 per condition")
    print(f"{'condition':<27}" + "".join(f"{k:>21}" for k in keys))
    for cond, row in table.items():
        print(f"{cond:<27}" + "".join(f"{row[k]['top1']:>21.1%}" for k in keys))
        if "fooled" in row[keys[0]]:
            print(f"{'  fooled by the decoy':<27}" + "".join(f"{row[k]['fooled']:>21.1%}" for k in keys))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "holdout"], default="dev")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--conditions", nargs="*", default=list(ALL_CONDITIONS), choices=list(ALL_CONDITIONS))
    ap.add_argument("--aggregate-only", action="store_true")
    ap.add_argument("--max-tasks", type=int, default=0, help="run at most N pending tasks, then aggregate (0 = all)")
    args = ap.parse_args()
    cases = load_split(args.split)
    gts = {c["case_id"]: c["ground_truth_service"] for c in cases}
    root_causes = sorted(load_root_cause_services())
    ckpt = ROOT / "eval" / "results" / f"noise_{args.split}.jsonl"
    done = {}
    if ckpt.exists():
        for line in ckpt.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done[(r["case_id"], r["condition"], r["level"])] = r

    if not args.aggregate_only:
        todo = [t for t in task_list(cases, args.conditions) if t not in done]
        if args.max_tasks:
            todo = todo[:args.max_tasks]
        print(f"{len(todo)} tasks to run ({len(done)} already in {ckpt.name})", flush=True)
        jobs = [(cid, cond, lv, gts[cid], root_causes) for cid, cond, lv in todo]
        results = map(run_task, jobs) if args.workers <= 1 else \
            ProcessPoolExecutor(max_workers=args.workers).map(run_task, jobs)
        with ckpt.open("a", encoding="utf-8") as fh:
            for i, r in enumerate(results, 1):
                fh.write(json.dumps(r) + "\n")
                fh.flush()
                done[(r["case_id"], r["condition"], r["level"])] = r
                if i % 50 == 0:
                    print(f"  {i}/{len(todo)}", flush=True)

    rows = [done[t] for t in task_list(cases, list(ALL_CONDITIONS)) if t in done]
    table = aggregate(rows)
    print_table(table, args.split, len(cases))
    out = ROOT / "eval" / "results" / f"noise_{args.split}.json"
    out.write_text(json.dumps({"split": args.split, "n_cases": len(cases), "layers": DEFAULT_LAYERS.name(),
                               "levels": {k: vars(v) for k, v in noise.LEVELS.items()},
                               "table": table}, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
