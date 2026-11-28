"""First run of the frozen agent (eval/FROZEN_AGENT_v2.md) on RE3, as pre-registered in
eval/PREREG_AGENT_RE3.md. No agent code, prompt or validator is changed: this runner only
imports the frozen functions (build_agent_input, diagnose, PerunClient from
src/house_agent.py; write_usage from src/agent_eval.py).

Candidates: the rule's set (a) from src/eval_re3.py (all services with a `_cpu` column,
no labels). The agent sees each case under an opaque id (case_NN); the mapping is written
to eval/agent_case_map_re3.json. Before any request, the serialized agent input is checked
not to contain any RCAEval case name.

Budget: a case is "over budget" if its estimated input tokens per call plus the max output
(MAX_OUTPUT_TOKENS) exceed the per-case cap (CASE_TOKEN_CAP). Estimate = request characters
(system prompt + agent input + tool schema) / CHARS_PER_TOKEN, calibrated as the minimum
chars/token over the first calls of the leak-free dev13_v3 run. Over-budget cases are
NOT run and NOT truncated; they are recorded and count as agent misses.

The comparison rule is v3 with candidate set (a), read from eval/results_rule_re3.json.

Writes eval/results_agent_re3.json and appends run "re3_agent" (suite RE3) to
eval/agent_usage.json.
Usage: python -m src.agent_eval_re3 [--estimate-only]
"""

from __future__ import annotations

import json
import sys
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pandas as pd

from src.agent_eval import write_usage
from src.eval import accuracy
from src.eval_re3 import cpu_candidates
from src.house_agent import (CASE_TOKEN_CAP, MAX_OUTPUT_TOKENS, MODEL, PROMPT_VERSION, ApiUnavailable,
                             PerunClient, _request_kwargs, build_agent_input, diagnose, load_prompt)
from src.loader import load_case

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
EVAL = ROOT / "eval"
CASES = EVAL / "cases_re3.json"
RULE = EVAL / "results_rule_re3.json"
OUT = EVAL / "results_agent_re3.json"
CASE_MAP = EVAL / "agent_case_map_re3.json"
RUN_NAME = "re3_agent"
MODE = "tools"
CHARS_PER_TOKEN = 3.15  # min chars/token over dev13_v3 first calls (range 3.15-3.29)


def estimate_input_tokens(agent_input: dict, system: str) -> int:
    chars = (len(system) + len(json.dumps(agent_input, separators=(",", ":")))
             + len(json.dumps(_request_kwargs(MODE, agent_input["candidates"]))))
    return round(chars / CHARS_PER_TOKEN)


def rank_of(gt, ranking):
    return ranking.index(gt) + 1 if gt in ranking else None


def breakdown(rows, key, subset=None):
    rs = [r for r in rows if subset is None or subset(r)]
    out = {"n": len(rs), "top1": accuracy([r[key] for r in rs], 1), "top3": accuracy([r[key] for r in rs], 3)}
    for g in ("system", "fault"):
        groups = defaultdict(list)
        for r in rs:
            groups[r[g]].append(r[key])
        out[f"per_{g}"] = {k: {"n": len(v), "top1": accuracy(v, 1), "top3": accuracy(v, 3)} for k, v in sorted(groups.items())}
    return out


def main(estimate_only: bool) -> None:
    cases = json.loads(CASES.read_text())
    all_names = set(pd.read_parquet(DATA / "cases.parquet", columns=["case"])["case"])
    rule = {r["case_id"]: r for r in json.loads(RULE.read_text())["cases"]}
    system, _ = load_prompt()

    case_map = {f"case_{i:02d}": c["case_id"] for i, c in enumerate(cases, 1)}
    prepared = []
    for (opaque, _), c in zip(case_map.items(), cases):
        case = load_case(DATA / c["case_id"])
        cands = cpu_candidates(case["metrics"])
        ai = build_agent_input(case, cands, opaque_id=opaque)
        blob = json.dumps(ai)
        leaked = [n for n in all_names if n in blob]
        if leaked:
            raise SystemExit(f"leak guard: case names in agent input for {opaque}: {leaked[:3]}")
        est = estimate_input_tokens(ai, system)
        prepared.append({"c": c, "opaque": opaque, "input": ai, "n_candidates": len(cands), "est_input_tokens": est,
                         "over_budget": est + MAX_OUTPUT_TOKENS > CASE_TOKEN_CAP})

    over = [p for p in prepared if p["over_budget"]]
    print(f"over budget: {len(over)} of {len(prepared)} (cap {CASE_TOKEN_CAP}, max output {MAX_OUTPUT_TOKENS})")
    if estimate_only:
        for p in over:
            print(f"  {p['c']['case_id']:<34} candidates={p['n_candidates']} est_input={p['est_input_tokens']}")
        return

    CASE_MAP.write_text(json.dumps(case_map, indent=2) + "\n")
    client = PerunClient()
    stop = threading.Event()

    def run(p):
        empty = {"input_tokens": 0, "output_tokens": 0, "requests": 0, "calls": []}
        if p["over_budget"]:
            return {"ok": False, "failure": "over budget (not run)", "usage": empty, "attempts": []}
        if stop.is_set():
            return {"ok": False, "failure": "not run: stopped after API failure", "usage": empty, "attempts": []}
        try:
            return diagnose(p["input"], client, mode=MODE)
        except ApiUnavailable as e:
            stop.set()
            return {"ok": False, "failure": f"API: {e}", "usage": empty, "attempts": []}

    with ThreadPoolExecutor(max_workers=4) as pool:
        outputs = list(pool.map(run, prepared))

    rows, usage_rows = [], []
    for p, out in zip(prepared, outputs):
        c, ans = p["c"], out.get("answer")
        gt = c["ground_truth_service"]
        os_ = ans["obvious_suspect"] if ans else None
        attempts = out.get("attempts") or []
        r3 = rule[c["case_id"]]["a"]["v3"]
        rows.append({
            "case_id": c["case_id"], "opaque_id": p["opaque"], "system": c["system"], "fault": c["fault"],
            "ground_truth_service": gt, "n_candidates": p["n_candidates"],
            "est_input_tokens": p["est_input_tokens"], "over_budget": p["over_budget"],
            "obvious_suspect": p["input"]["obvious_suspect"],
            "agent_ok": out["ok"], "failure": out.get("failure"),
            "agent_prediction": ans["root_service"] if ans else None,
            "agent_fault_type": ans["fault_type"] if ans else None,
            "agent_confidence": ans["confidence"] if ans else None,
            "agent_rank": rank_of(gt, ans["ranking"]) if ans else None,
            "obvious_suspect_verdict": os_["verdict"] if os_ else None,
            "obvious_suspect_reason": os_["reason"] if os_ else None,
            "obvious_suspect_is_gt": p["input"]["obvious_suspect"] == gt,
            "rule_v3_prediction": r3["prediction"], "rule_v3_rank": r3["rank"],
            "consistency_rejections": sum(any(e.startswith("consistency:") for e in a.get("errors", [])) for a in attempts),
            "truncations": sum(a.get("finish_reason") == "length" for a in attempts),
            "attempts": attempts, "answer": ans,
        })
        u = out["usage"]
        usage_rows.append({"case_id": c["case_id"], "opaque_id": p["opaque"], "suite": "RE3",
                           "over_budget": p["over_budget"], "est_input_tokens": p["est_input_tokens"],
                           "input_tokens": u["input_tokens"], "output_tokens": u["output_tokens"],
                           "total_tokens": u["input_tokens"] + u["output_tokens"], "requests": u["requests"],
                           "calls": u["calls"]})

    ran = lambda r: not r["over_budget"]
    rej = [r for r in rows if r["obvious_suspect_verdict"] == "rejected"]
    acc = [r for r in rows if r["obvious_suspect_verdict"] == "accepted"]
    total = {k: sum(u[k] for u in usage_rows) for k in ("input_tokens", "output_tokens", "total_tokens", "requests")}
    summary = {
        "prereg": "eval/PREREG_AGENT_RE3.md", "suite": "RE3", "model": MODEL, "prompt_version": PROMPT_VERSION,
        "candidates": "set (a): all services with a _cpu column",
        "n_cases": len(rows), "over_budget": [r["case_id"] for r in rows if r["over_budget"]],
        "agent_valid_answers": sum(r["agent_ok"] for r in rows),
        "agent_all90": breakdown(rows, "agent_rank"),
        "rule_v3_all90": breakdown(rows, "rule_v3_rank"),
        "agent_run_subset": breakdown(rows, "agent_rank", ran),
        "rule_v3_run_subset": breakdown(rows, "rule_v3_rank", ran),
        "obvious_suspect": {"rejected": len(rej), "rejected_correctly": sum(not r["obvious_suspect_is_gt"] for r in rej),
                            "accepted": len(acc), "accepted_correctly": sum(r["obvious_suspect_is_gt"] for r in acc)},
        "consistency": {"cases_with_rejection": sum(r["consistency_rejections"] > 0 for r in rows),
                        "fixed_by_retry": sum(r["agent_ok"] for r in rows if r["consistency_rejections"] > 0)},
        "truncations": sum(r["truncations"] for r in rows),
        "failures": {r["case_id"]: r["failure"] for r in rows if not r["agent_ok"]},
        "tokens": total,
    }
    OUT.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2) + "\n")
    write_usage(RUN_NAME, {"timestamp": datetime.now().astimezone().isoformat(timespec="seconds"), "suite": "RE3",
                           "model": MODEL, "mode": MODE, "prompt_version": PROMPT_VERSION,
                           "max_output_tokens": MAX_OUTPUT_TOKENS, "case_token_cap": CASE_TOKEN_CAP,
                           "empty_responses_counted": True, "over_budget_not_run": summary["over_budget"],
                           "total": total, "cases": usage_rows})
    print(json.dumps({k: v for k, v in summary.items() if k not in ("over_budget",)}, indent=1)[:6000])


if __name__ == "__main__":
    main("--estimate-only" in sys.argv)
