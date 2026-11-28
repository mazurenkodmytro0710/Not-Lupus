"""Eval the HouseOps agent against the frozen evidence rule.

Sets
  dev13      balanced 10-case subset of eval/cases_30.json (group "dev10") plus the 3 dev
             cases the frozen rule ranks wrong (group "dev_misses")
             -> eval/results_agent_dev13_v3.json
  holdout30  seeded random sample (seed 43) of eval/cases_holdout.json, excluding the
             cases of eval/cases_agent_holdout30.json (seen in an invalid run) and
             eval/cases_30.json; saved once to eval/cases_agent_holdout30_v2.json
             -> eval/results_agent_holdout30_v2.json

The model sees each case only under an opaque id (case_01, ...). The mapping to the
real case name is written to eval/agent_case_map_<run>.json and used only here.

dev10 subset: deterministic greedy pick on metadata only (no results used): each step
takes the next case that minimises (fault count, system count, service count),
ties by order in cases_30.json.

Token usage of every call (including empty / truncated responses) is appended per
run to eval/agent_usage.json.

Usage:
  python -m src.agent_eval dev13
  python -m src.agent_eval sample_holdout
  python -m src.agent_eval holdout30
"""

from __future__ import annotations

import json
import random
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from src.candidates import case_candidates, load_root_cause_services
from src.eval import accuracy
from src.evidence import evidence_pack
from src.house_agent import (CASE_TOKEN_CAP, MAX_OUTPUT_TOKENS, MODEL, PROMPT_VERSION, ApiUnavailable,
                             PerunClient, build_agent_input, diagnose)
from src.loader import load_case
from src.scoring import rank_by_evidence

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
EVAL = ROOT / "eval"
DEV = EVAL / "cases_30.json"
HOLDOUT = EVAL / "cases_holdout.json"
HOLDOUT_SAMPLE_V1 = EVAL / "cases_agent_holdout30.json"   # seen in an invalid (leaky) run: excluded
HOLDOUT_SAMPLE = EVAL / "cases_agent_holdout30_v2.json"
USAGE = EVAL / "agent_usage.json"
OUTPUTS = {"dev13": EVAL / "results_agent_dev13_v3.json", "holdout30": EVAL / "results_agent_holdout30_v2.json"}
RUN_NAMES = {"dev13": "dev13_v3", "holdout30": "holdout30_v2"}
# Opaque id -> real case name. Used only here, never sent to the model.
CASE_MAPS = {"dev13": EVAL / "agent_case_map_dev13_v3.json", "holdout30": EVAL / "agent_case_map_holdout30_v2.json"}
# Runs whose agent input leaked the ground truth via case_id (see eval/INVALID_RUNS.md).
INVALID_RUNS = ["dev13_v1", "dev13_v2", "holdout30"]
N_DEV = 10
N_HOLDOUT, SEED = 30, 43
# Cases the frozen rule ranks wrong on the dev set (eval/results_evidence.json).
DEV_MISSES = ["re2ob_checkoutservice_delay_2", "re2tt_ts-auth-service_loss_1", "re2tt_ts-order-service_mem_2"]
MODE = "tools"


def select_subset(cases: list[dict], n: int = N_DEV) -> list[dict]:
    chosen, fc, sc, vc = [], Counter(), Counter(), Counter()
    pool = list(enumerate(cases))
    for _ in range(n):
        i, c = min(pool, key=lambda ic: (fc[ic[1]["fault"]], sc[ic[1]["system"]], vc[ic[1]["service"]], ic[0]))
        pool.remove((i, c))
        chosen.append(c)
        fc[c["fault"]] += 1; sc[c["system"]] += 1; vc[c["service"]] += 1
    return chosen


def dev13_cases() -> list[dict]:
    dev = json.loads(DEV.read_text())
    cases = [c | {"group": "dev10"} for c in select_subset(dev)]
    chosen = {c["case_id"] for c in cases}
    by_id = {c["case_id"]: c for c in dev}
    for cid in DEV_MISSES:
        if cid not in by_id:
            raise SystemExit(f"{cid} is not in {DEV.name}")
        if cid not in chosen:
            cases.append(by_id[cid] | {"group": "dev_misses"})
    return cases


def sample_holdout() -> None:
    if HOLDOUT_SAMPLE.exists():
        raise SystemExit(f"{HOLDOUT_SAMPLE.name} already exists; not re-sampling")
    excluded = {c["case_id"] for c in json.loads(HOLDOUT_SAMPLE_V1.read_text())} | \
               {c["case_id"] for c in json.loads(DEV.read_text())}
    pool = [c for c in json.loads(HOLDOUT.read_text()) if c["case_id"] not in excluded]
    sample = random.Random(SEED).sample(pool, N_HOLDOUT)
    ids = {c["case_id"] for c in sample}
    overlap_v1 = len(ids & {c["case_id"] for c in json.loads(HOLDOUT_SAMPLE_V1.read_text())})
    overlap_dev = len(ids & {c["case_id"] for c in json.loads(DEV.read_text())})
    if overlap_v1 or overlap_dev:
        raise SystemExit(f"overlap: v1 sample {overlap_v1}, dev {overlap_dev}")
    HOLDOUT_SAMPLE.write_text(json.dumps(sample, indent=2) + "\n")
    print(f"Wrote {len(sample)} cases (seed {SEED}, pool {len(pool)}) to {HOLDOUT_SAMPLE.relative_to(ROOT)}")
    print(f" overlap with {HOLDOUT_SAMPLE_V1.name}: {overlap_v1}, with {DEV.name}: {overlap_dev}")
    print(" systems", dict(Counter(c["system"] for c in sample)), "faults", dict(Counter(c["fault"] for c in sample)))


def rank_of(gt: str, ranking: list[str]) -> int | None:
    return ranking.index(gt) + 1 if gt in ranking else None


def group_summary(rs: list[dict]) -> dict:
    agent_ranks = [r["agent_rank"] for r in rs]
    rule_ranks = [r["rule_rank"] for r in rs]
    rejected = [r for r in rs if r["obvious_suspect_verdict"] == "rejected"]
    accepted = [r for r in rs if r["obvious_suspect_verdict"] == "accepted"]
    cons_cases = [r for r in rs if r["consistency_rejections"] > 0]
    return {
        "n_cases": len(rs),
        "agent_valid_answers": sum(r["agent_ok"] for r in rs),
        "agent": {"top1": accuracy(agent_ranks, 1), "top3": accuracy(agent_ranks, 3)},
        "frozen_rule": {"top1": accuracy(rule_ranks, 1), "top3": accuracy(rule_ranks, 3)},
        "obvious_suspect": {
            "rejected": len(rejected),
            "rejected_correctly": sum(not r["obvious_suspect_is_gt"] for r in rejected),
            "accepted": len(accepted),
            "accepted_correctly": sum(r["obvious_suspect_is_gt"] for r in accepted),
        },
        "consistency": {
            "rejected_attempts": sum(r["consistency_rejections"] for r in rs),
            "cases_with_rejection": len(cons_cases),
            "fixed_by_retry": sum(r["agent_ok"] for r in cons_cases),
        },
        "truncations": sum(r["truncations"] for r in rs),
        "failures": {r["case_id"]: r["failure"] for r in rs if not r["agent_ok"]},
    }


def evaluate(set_name: str) -> None:
    if set_name == "dev13":
        cases = dev13_cases()
    else:
        if not HOLDOUT_SAMPLE.exists():
            raise SystemExit("run `python -m src.agent_eval sample_holdout` first")
        cases = [c | {"group": "holdout30"} for c in json.loads(HOLDOUT_SAMPLE.read_text())]

    root_causes = load_root_cause_services()
    client = PerunClient()

    case_map = {f"case_{i:02d}": c["case_id"] for i, c in enumerate(cases, 1)}
    CASE_MAPS[set_name].write_text(json.dumps(case_map, indent=2) + "\n")
    prepared = []
    for (opaque, _), c in zip(case_map.items(), cases):
        case = load_case(DATA / c["case_id"])
        cands = case_candidates(case["metrics"], root_causes)
        rule_ranking = [s for s, _ in rank_by_evidence(evidence_pack(case, cands))]
        prepared.append((c | {"opaque_id": opaque}, build_agent_input(case, cands, opaque_id=opaque), rule_ranking))

    stop = threading.Event()  # set on the first ApiUnavailable: no new cases start after it

    def run(item):
        _, agent_input, _ = item
        empty = {"input_tokens": 0, "output_tokens": 0, "requests": 0, "calls": []}
        if stop.is_set():
            return {"ok": False, "failure": "not run: stopped after API failure", "usage": empty, "attempts": []}
        try:
            return diagnose(agent_input, client, mode=MODE)
        except ApiUnavailable as e:
            stop.set()
            return {"ok": False, "failure": f"API: {e}", "usage": empty, "attempts": []}

    with ThreadPoolExecutor(max_workers=4) as pool:
        outputs = list(pool.map(run, prepared))

    rows, usage_rows = [], []
    for (c, agent_input, rule_ranking), out in zip(prepared, outputs):
        gt = c["ground_truth_service"]
        ans = out.get("answer")
        os_ = ans["obvious_suspect"] if ans else None
        attempts = out.get("attempts") or []
        rows.append({
            "case_id": c["case_id"], "opaque_id": c["opaque_id"], "group": c["group"],
            "system": c["system"], "fault": c["fault"],
            "ground_truth_service": gt,
            "obvious_suspect": agent_input["obvious_suspect"],
            "agent_ok": out["ok"], "failure": out.get("failure"),
            "agent_prediction": ans["root_service"] if ans else None,
            "agent_fault_type": ans["fault_type"] if ans else None,
            "agent_confidence": ans["confidence"] if ans else None,
            "agent_rank": rank_of(gt, ans["ranking"]) if ans else None,
            "obvious_suspect_verdict": os_["verdict"] if os_ else None,
            "obvious_suspect_is_gt": agent_input["obvious_suspect"] == gt,
            "rule_prediction": rule_ranking[0], "rule_rank": rank_of(gt, rule_ranking),
            "consistency_rejections": sum(any(e.startswith("consistency:") for e in a.get("errors", []))
                                          for a in attempts),
            "truncations": sum(a.get("finish_reason") == "length" for a in attempts),
            "attempts": attempts, "answer": ans,
        })
        u = out["usage"]
        usage_rows.append({"case_id": c["case_id"], "group": c["group"], "input_tokens": u["input_tokens"],
                           "output_tokens": u["output_tokens"], "total_tokens": u["input_tokens"] + u["output_tokens"],
                           "requests": u["requests"], "calls": u["calls"]})

    groups = sorted({r["group"] for r in rows}, key=["dev10", "dev_misses", "holdout30"].index)
    summary = {"set": set_name, "mode": MODE, "model": MODEL, "prompt_version": PROMPT_VERSION,
               "max_output_tokens": MAX_OUTPUT_TOKENS,
               "groups": {g: group_summary([r for r in rows if r["group"] == g]) for g in groups}}
    if len(groups) > 1:
        summary["all"] = group_summary(rows)
    OUTPUTS[set_name].write_text(json.dumps({"summary": summary, "cases": rows}, indent=2) + "\n")

    total = {k: sum(u[k] for u in usage_rows) for k in ("input_tokens", "output_tokens", "total_tokens", "requests")}
    write_usage(RUN_NAMES[set_name], {"timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
                                      "model": MODEL, "mode": MODE, "prompt_version": PROMPT_VERSION,
                                      "max_output_tokens": MAX_OUTPUT_TOKENS, "case_token_cap": CASE_TOKEN_CAP,
                                      "empty_responses_counted": True, "total": total, "cases": usage_rows})

    print(json.dumps(summary, indent=2))
    print("tokens:", total)
    for r, u in zip(rows, usage_rows):
        print(f'{r["case_id"]:<36} {r["group"]:<10} gt={r["ground_truth_service"]:<22} agent={str(r["agent_prediction"]):<22} '
              f'rank={r["agent_rank"]} rule={r["rule_prediction"]:<22} rule_rank={r["rule_rank"]} '
              f'OS={r["obvious_suspect"]}:{r["obvious_suspect_verdict"]} tok={u["total_tokens"]} '
              f'att={len(r["attempts"])} cons={r["consistency_rejections"]} trunc={r["truncations"]} '
              f'{r["failure"] or ""}')


def write_usage(run_name: str, run: dict) -> None:
    data = json.loads(USAGE.read_text()) if USAGE.exists() else {}
    if "runs" not in data:  # migrate the v1 file (single run, empty responses NOT counted)
        old = data
        data = {"team_budget_tokens": 100_000_000, "runs": {}}
        if old:
            data["runs"]["dev13_v1"] = old | {"empty_responses_counted": False}
    data["runs"][run_name] = run
    data["invalid_runs"] = {r: "agent input leaked ground truth via case_id; tokens were spent, results invalid"
                            for r in INVALID_RUNS if r in data["runs"]}
    data["total_all_runs"] = {k: sum(r["total"][k] for r in data["runs"].values())
                              for k in ("input_tokens", "output_tokens", "total_tokens", "requests")}
    USAGE.write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "sample_holdout":
        sample_holdout()
    elif arg in OUTPUTS:
        evaluate(arg)
    else:
        sys.exit("usage: python -m src.agent_eval [dev13|sample_holdout|holdout30]")
