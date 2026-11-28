"""Eval the HouseOps agent on a balanced 10-case subset of the dev set (eval/cases_30.json),
plus the 3 dev cases the frozen rule ranks wrong (DEV_MISSES), reported as a separate group.

Subset: deterministic greedy pick on metadata only (no results used): each step
takes the next case that minimises (fault count, system count, service count),
ties by order in cases_30.json.

Compares agent vs the frozen evidence rule on the same 10 cases (top-1 / top-3),
counts obvious-suspect rejections and whether they were right.
Writes eval/results_agent_dev10.json and eval/agent_usage.json.

Usage: python -m src.agent_eval [tools|json_schema|json_object]   (default: tools)
"""

from __future__ import annotations

import json
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src.candidates import case_candidates, load_root_cause_services
from src.eval import accuracy
from src.evidence import evidence_pack
from src.house_agent import (CASE_TOKEN_CAP, MODEL, PROMPT_VERSION, ApiUnavailable, PerunClient,
                             build_agent_input, diagnose)
from src.loader import load_case
from src.scoring import rank_by_evidence

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DEV = ROOT / "eval" / "cases_30.json"
OUT = ROOT / "eval" / "results_agent_dev10.json"
USAGE = ROOT / "eval" / "agent_usage.json"
N = 10
# Cases the frozen rule ranks wrong on the dev set (eval/results_evidence.json), added on request
# as a separate group so the agent is also measured where the rule fails.
DEV_MISSES = ["re2ob_checkoutservice_delay_2", "re2tt_ts-auth-service_loss_1", "re2tt_ts-order-service_mem_2"]


def select_subset(cases: list[dict], n: int = N) -> list[dict]:
    chosen, fc, sc, vc = [], Counter(), Counter(), Counter()
    pool = list(enumerate(cases))
    for _ in range(n):
        i, c = min(pool, key=lambda ic: (fc[ic[1]["fault"]], sc[ic[1]["system"]], vc[ic[1]["service"]], ic[0]))
        pool.remove((i, c))
        chosen.append(c)
        fc[c["fault"]] += 1; sc[c["system"]] += 1; vc[c["service"]] += 1
    return chosen


def rank_of(gt: str, ranking: list[str]) -> int | None:
    return ranking.index(gt) + 1 if gt in ranking else None


def main(mode: str) -> None:
    dev = json.loads(DEV.read_text())
    cases = [c | {"group": "dev10"} for c in select_subset(dev)]
    chosen = {c["case_id"] for c in cases}
    by_id = {c["case_id"]: c for c in dev}
    for cid in DEV_MISSES:
        if cid not in by_id:
            raise SystemExit(f"{cid} is not in {DEV.name}")
        if cid not in chosen:
            cases.append(by_id[cid] | {"group": "dev_misses"})
    root_causes = load_root_cause_services()
    client = PerunClient()

    prepared = []
    for c in cases:
        case = load_case(DATA / c["case_id"])
        cands = case_candidates(case["metrics"], root_causes)
        rule_ranking = [s for s, _ in rank_by_evidence(evidence_pack(case, cands))]
        prepared.append((c, build_agent_input(case, cands), rule_ranking))

    stop = threading.Event()  # set on the first ApiUnavailable: no new cases start after it
    zero = {"input_tokens": 0, "output_tokens": 0, "requests": 0}

    def run(item):
        c, agent_input, _ = item
        if stop.is_set():
            return {"ok": False, "api_error": "not run: stopped after API failure", "usage": dict(zero)}
        try:
            return diagnose(agent_input, client, mode=mode)
        except ApiUnavailable as e:
            stop.set()
            return {"ok": False, "api_error": str(e), "usage": dict(zero)}

    with ThreadPoolExecutor(max_workers=4) as pool:
        outputs = list(pool.map(run, prepared))

    rows, usage_rows = [], []
    for (c, agent_input, rule_ranking), out in zip(prepared, outputs):
        gt = c["ground_truth_service"]
        ans = out.get("answer")
        agent_ranking = ans["ranking"] if ans else []
        os_ = ans["obvious_suspect"] if ans else None
        rows.append({
            "case_id": c["case_id"], "group": c["group"], "system": c["system"], "fault": c["fault"],
            "ground_truth_service": gt,
            "obvious_suspect": agent_input["obvious_suspect"],
            "agent_ok": out["ok"], "api_error": out.get("api_error"),
            "agent_prediction": ans["root_service"] if ans else None,
            "agent_fault_type": ans["fault_type"] if ans else None,
            "agent_confidence": ans["confidence"] if ans else None,
            "agent_rank": rank_of(gt, agent_ranking),
            "obvious_suspect_verdict": os_["verdict"] if os_ else None,
            "obvious_suspect_is_gt": agent_input["obvious_suspect"] == gt,
            "rule_prediction": rule_ranking[0], "rule_rank": rank_of(gt, rule_ranking),
            "attempts": out.get("attempts"), "answer": ans,
        })
        u = out["usage"]
        last = (out.get("attempts") or [{}])[-1]
        usage_rows.append({"case_id": c["case_id"], "group": c["group"], "attempts": len(out.get("attempts") or []),
                           "last_finish_reason": last.get("finish_reason"), **u,"total_tokens": u["input_tokens"] + u["output_tokens"]})

    def group_summary(rs: list[dict]) -> dict:
        agent_ranks = [r["agent_rank"] for r in rs]
        rule_ranks = [r["rule_rank"] for r in rs]
        rejected = [r for r in rs if r["obvious_suspect_verdict"] == "rejected"]
        accepted = [r for r in rs if r["obvious_suspect_verdict"] == "accepted"]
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
        }

    summary = {"mode": mode, "model": MODEL, "prompt_version": PROMPT_VERSION,
               "groups": {g: group_summary([r for r in rows if r["group"] == g])
                          for g in ("dev10", "dev_misses")},
               "all": group_summary(rows)}
    total = {k: sum(u[k] for u in usage_rows) for k in ("input_tokens", "output_tokens", "total_tokens", "requests")}

    OUT.write_text(json.dumps({"summary": summary, "cases": rows}, indent=2) + "\n")
    USAGE.write_text(json.dumps({"model": MODEL, "mode": mode, "prompt_version": PROMPT_VERSION,
                                 "case_token_cap": CASE_TOKEN_CAP, "team_budget_tokens": 100_000_000,
                                 "total": total, "cases": usage_rows}, indent=2) + "\n")

    print(json.dumps(summary, indent=2))
    print("tokens:", total)
    for r, u in zip(rows, usage_rows):
        print(f'{r["case_id"]:<36} gt={r["ground_truth_service"]:<22} agent={str(r["agent_prediction"]):<22} '
              f'rank={r["agent_rank"]} rule={r["rule_prediction"]:<22} OS={r["obvious_suspect"]}:{r["obvious_suspect_verdict"]} '
              f'tok={u["total_tokens"]} ok={r["agent_ok"]} {r["api_error"] or ""}')


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "tools"
    main(mode)
