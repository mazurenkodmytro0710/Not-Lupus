"""Export the offline demo data: demo/data/cases_demo.json (+ cases_demo.js for file:// use).

Replays SAVED results only (no LLM, no network). Sources, all valid per eval/INVALID_RUNS.md:
- eval/results_agent_dev13_v3.json      (leak-free dev-13 run)
- eval/results_agent_holdout30_v2.json  (leak-free holdout-v2 run)

Evidence ids in the saved answers are mapped to human-readable lines by rebuilding the
agent input with the same frozen code (src/house_agent.build_agent_input over the frozen
evidence pack). This is deterministic; every cited id must exist, otherwise the export stops.

Series: CPU of the obvious suspect; the true service's strongest metric signal
according to the frozen rule (latency-90 if its strongest signal is a log template);
and the true service's latency-90. All as 10-second means over the whole window,
time relative to inject_time.

Usage: python -m src.export_demo
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from src.candidates import case_candidates, load_root_cause_services
from src.evidence import evidence_pack
from src.house_agent import build_agent_input
from src.loader import load_case
from src.scoring import score_service

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
EVAL = ROOT / "eval"
OUT_DIR = ROOT / "demo" / "data"

# (case, results file, why it is in the demo)
CASES = [
    ("re2tt_ts-auth-service_loss_1", "results_agent_dev13_v3.json",
     "The rule was wrong (true cause ranked 2nd); the agent found the cause."),
    ("re2tt_ts-order-service_mem_2", "results_agent_dev13_v3.json",
     "The rule was misled by a neighbour's diskio; the agent found the cause."),
    ("re2tt_ts-order-service_loss_1", "results_agent_holdout30_v2.json",
     "Holdout: the agent rejected the obvious suspect; the rule was wrong."),
]
BUCKET_S = 10


def _fmt(x: float) -> str:
    """3 significant digits; thousands written out with a space (60 200, not 6.02e+04)."""
    if abs(x) >= 1000:
        return f"{float(f'{x:.3g}'):,.0f}".replace(",", " ")
    return f"{x:.3g}"


def _value(metric: str, x: float) -> str:
    if metric.startswith("latency"):
        return f"{_fmt(x * 1000)} ms"
    if metric == "mem":
        return f"{_fmt(x / 1e6)} MB"
    return _fmt(x)


def evidence_line(it: dict, n_candidates: int) -> str:
    s = it["service"]
    if it["kind"] == "metric":
        m = it["metric"]
        return (f"{s}: {m} {_value(m, it['before'])} → {_value(m, it['after'])} "
                f"(rel_change {int(round(it['rel_change'] * 100)):+d}%)")
    if it["kind"] == "log":
        t = it["template"] if len(it["template"]) <= 90 else it["template"][:89] + "…"
        return f"{s}: log template «{t}», lines before/after {it['before']} → {it['after']}"
    if it["kind"] == "mean_cpu":
        return f"{s}: mean CPU over the window {_fmt(it['value'])} (rank {it['rank']} of {n_candidates})"
    raise ValueError(f"unknown evidence kind {it['kind']!r}")


def series(metrics: pd.DataFrame, column: str, inject_time: int) -> dict:
    t = (metrics["time"] - inject_time) // BUCKET_S * BUCKET_S
    s = metrics[column].groupby(t).mean()
    return {"column": column, "t": [int(x) for x in s.index],
            "v": [None if pd.isna(v) else float(f"{v:.5g}") for v in s.to_numpy()]}


def cited_ids(ans: dict) -> list[str]:
    ids = list(ans["obvious_suspect"]["evidence"])
    for h in ans["hypotheses"]:
        ids += h["supporting"] + h["refuting"]
    ids += [s["evidence_id"] for s in ans["evidence_chain"]]
    return list(dict.fromkeys(ids))


def export_case(case_id: str, results_file: str, why: str, root_causes: set[str]) -> dict:
    results = {r["case_id"]: r for r in json.loads((EVAL / results_file).read_text())["cases"]}
    if case_id not in results:
        raise SystemExit(f"{case_id} not in {results_file}")
    r = results[case_id]
    ans = r["answer"]
    if not ans:
        raise SystemExit(f"{case_id}: no valid agent answer in {results_file}")

    case = load_case(DATA / case_id)
    cands = case_candidates(case["metrics"], root_causes)
    agent_input = build_agent_input(case, cands, opaque_id=r["opaque_id"])
    if agent_input["obvious_suspect"] != r["obvious_suspect"]:
        raise SystemExit(f"{case_id}: rebuilt obvious suspect differs from the saved one")
    items = {it["id"]: it for it in agent_input["evidence"]}
    missing = [i for i in cited_ids(ans) if i not in items]
    if missing:
        raise SystemExit(f"{case_id}: cited evidence ids not in the rebuilt pack: {missing}")

    gt = r["ground_truth_service"]
    gt_score = score_service(evidence_pack(case, cands)[gt])
    sig = gt_score["top_signal"] or ""
    metric = sig.split(":", 1)[1] if sig.startswith("metric:") else "latency-90"
    os_ = ans["obvious_suspect"]

    return {
        "case_name": case_id,
        "why": why,
        "source": f"eval/{results_file}",
        "opaque_id": r["opaque_id"],
        "system": r["system"],
        "label": {"service": gt, "fault": r["fault"]},
        "inject_time": int(case["inject_time"]),
        "candidates": cands,
        "obvious_suspect": {"service": os_["service"], "verdict": os_["verdict"],
                            "reason": os_["reason"], "evidence": os_["evidence"]},
        "hypotheses": [{k: h[k] for k in ("service", "claim", "verdict", "supporting", "refuting")}
                       for h in ans["hypotheses"]],
        "root_service": ans["root_service"],
        "fault_type": ans["fault_type"],
        "confidence": ans["confidence"],
        "ranking": ans["ranking"],
        "evidence_chain": ans["evidence_chain"],
        "rule": {"prediction": r["rule_prediction"], "ground_truth_rank": r["rule_rank"]},
        "evidence": {i: evidence_line(items[i], len(cands)) for i in cited_ids(ans)},
        "series": {
            "suspect_cpu": series(case["metrics"], f"{os_['service']}_cpu", case["inject_time"])
                           | {"metric": "cpu", "service": os_["service"]},
            "true_signal": series(case["metrics"], f"{gt}_{metric}", case["inject_time"])
                           | {"metric": metric, "service": gt},
            "true_latency90": series(case["metrics"], f"{gt}_latency-90", case["inject_time"])
                              | {"metric": "latency-90", "service": gt},
        },
    }


def main() -> None:
    root_causes = load_root_cause_services()
    payload = {
        "note": "replay of saved results; no live model calls",
        "bucket_seconds": BUCKET_S,
        "cases": [export_case(cid, f, why, root_causes) for cid, f, why in CASES],
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    (OUT_DIR / "cases_demo.json").write_text(text + "\n")
    # Same data as a script, so index.html works offline without fetch, also via file://.
    (OUT_DIR / "cases_demo.js").write_text(f"window.DEMO_DATA = {text};\n")
    for c in payload["cases"]:
        print(f"{c['case_name']:<32} OS={c['obvious_suspect']['service']}:{c['obvious_suspect']['verdict']:<9} "
              f"agent={c['root_service']:<18} rule={c['rule']['prediction']:<18} label={c['label']['service']} "
              f"signal={c['series']['true_signal']['metric']} evidence_lines={len(c['evidence'])}")


if __name__ == "__main__":
    main()
