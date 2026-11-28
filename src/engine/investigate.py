"""One full Dr. House investigation for one case. Deterministic, no LLM, no ground truth.

Stages (see docs/PLAN.md):
1 detect      which candidates deviate from their own pre-incident baseline at all
2 suspect     the obvious suspect = highest mean CPU (what a naive on-call would blame)
3 hypotheses  obvious suspect + top of the evidence ranking
4 evidence    devil's-advocate checks for every hypothesis (deviation, already-high, onset,
              victim-of-callee, trace self-degradation)
5 diagnosis   re-ranked root cause (src/engine/rank.py), fault type, deterministic confidence
6 explain     templated narrative; every sentence cites evidence ids from `evidence`
"""

from __future__ import annotations

import pandas as pd

from src.engine import fault_type as ft
from src.engine.rank import PROMOTE, Layers, rerank, trace_locus
from src.engine.traces import service_trace_summary
from src.scoring import score_service

DEFAULT_LAYERS = Layers(corroborate=True, victim=False, trace_promote=True, onset=False)  # dev A/B winner, see docs/PROGRESS.md
N_HYPOTHESES = 4
ALREADY_HIGH = 0.2      # obvious suspect: CPU rel change below this = "it was already high"
DETECT_MIN = 0.5        # a candidate "deviates" when its frozen score is >= this
WEAK_RATIO = 0.5        # a hypothesis is "much weaker" below this fraction of the top score
ONSET_NEAR_S = 30       # onset within this many seconds of the earliest candidate counts as "first"

RECOMMENDATIONS = {
    "cpu": "Check CPU limits / throttling of {s}; profile hot paths; scale out {s}.",
    "mem": "Check memory growth / OOM kills of {s}; inspect heap and container memory limit.",
    "disk": "Check disk I/O of {s} (noisy neighbour, log volume, volume throughput).",
    "socket": "Check open connections of {s} (connection-pool exhaustion, leaked sockets).",
    "delay": "Check network path of {s} (pod network, sidecar, netem/CNI); review timeouts.",
    "loss": "Check packet loss on {s}'s network; review retries and circuit breakers of its callers.",
}


def _fmt(x: float) -> str:
    return f"{x:.4g}"


def _isnum(x) -> bool:
    return x is not None and x == x  # rejects None and NaN


def _metric_items(f: dict, s: str) -> list[dict]:
    items = []
    if s in f["cpu"]:
        items.append({"id": f"c.{s}", "service": s, "source": "metric", "kind": "mean_cpu",
                      "value": f["cpu"][s], "text": f"mean CPU of {s} over the window = {_fmt(f['cpu'][s])}"})
    for m, d in f["pack"][s]["metrics"].items():
        items.append({"id": f"m.{s}.{m}", "service": s, "source": "metric", "kind": "metric_delta",
                      "metric": m, "before": d["before"], "after": d["after"], "rel_change": d["rel_change"],
                      "text": f"{s} {m}: {_fmt(d['before'])} -> {_fmt(d['after'])} ({d['rel_change']:+.0%})"})
    o = f["onsets"].get(s, {})
    if o.get("onset_s") is not None:
        items.append({"id": f"o.{s}", "service": s, "source": "metric", "kind": "onset",
                      "onset_s": o["onset_s"], "metric": o["metric"],
                      "text": f"{s} starts deviating at t{o['onset_s']:+.0f}s ({o['metric']})"})
    return items


def _log_items(f: dict, s: str) -> list[dict]:
    return [{"id": f"l.{s}.{k}", "service": s, "source": "log", "kind": "log_template",
             "template": t["template"][:200], "before": t["before"], "after": t["after"],
             "text": f"{s} log '{t['template'][:80]}': {t['before']} -> {t['after']} lines"}
            for k, t in enumerate((f["pack"][s]["logs"] or {}).get("top_templates", []), 1)]


def _trace_text(s: str, t: dict) -> str:
    if t["in_change"] is None:
        return f"{s}: no traced callers"
    base = f"calls into {s} changed {t['in_change']:+.0%}, its own outbound calls {t['out_change']:+.0%}"
    return base + (" -> explained by its callees" if t["explained_by_callee"] else "")


def _trace_items(f: dict, candidates: list[str], trace: dict) -> list[dict]:
    items = [{"id": f"s.{s}", "service": s, "source": "trace", "kind": "trace_self", **t,
              "text": _trace_text(s, t)} for s, t in sorted(trace.items())]
    for e in f["edges"]:
        if (e["caller"] in candidates or e["callee"] in candidates) and _isnum(e.get("rel")):
            items.append({"id": f"t.{e['caller']}>{e['callee']}", "service": e["callee"], "source": "trace",
                          "kind": "edge", "caller": e["caller"], "callee": e["callee"],
                          "p50_before": e["p50_before"], "p50_after": e["p50_after"], "rel": e["rel"],
                          "degraded": e["degraded"],
                          "text": f"calls {e['caller']} -> {e['callee']}: p50 {e['p50_before'] / 1000:.1f} ms -> "
                                  f"{e['p50_after'] / 1000:.1f} ms ({e['rel']:+.0%})"})
    return items


def evidence_items(f: dict, candidates: list[str], trace: dict) -> list[dict]:
    items = []
    for s in candidates:
        items += _metric_items(f, s) + _log_items(f, s)
    return items + _trace_items(f, candidates, trace)


def _signal_id(f: dict, s: str, sig: str | None) -> str | None:
    if sig and sig.startswith("metric:"):
        return f"m.{s}.{sig[7:]}"
    if sig and sig.startswith("log:"):
        tops = (f["pack"][s]["logs"] or {}).get("top_templates", [])
        k = next((i for i, t in enumerate(tops, 1) if t["template"] == sig[4:]), None)
        return f"l.{s}.{k}" if k else None
    return None


def _check(name: str, verdict: str, evidence: list, text: str) -> dict:
    return {"check": name, "verdict": verdict, "evidence": [e for e in evidence if e], "text": text}


def _deviation_check(s: str, info: dict, top_score: float, sig_id: str | None) -> dict:
    sc = info["score"]
    if top_score > 0 and sc >= top_score:
        return _check("deviation", "for", [sig_id], f"largest deviation from its own baseline of all candidates (score {sc:.3g})")
    if sc < WEAK_RATIO * top_score:
        return _check("deviation", "against", [sig_id], f"deviates far less than the leader (score {sc:.3g} vs {top_score:.3g})")
    return _check("deviation", "neutral", [sig_id], f"deviation comparable to the leader (score {sc:.3g} vs {top_score:.3g})")


def _already_high_check(s: str, cpu: dict) -> dict:
    if cpu["rel_change"] < ALREADY_HIGH:
        return _check("already_high", "against", [f"c.{s}", f"m.{s}.cpu"],
                      f"its CPU was already high before the incident ({_fmt(cpu['before'])} -> "
                      f"{_fmt(cpu['after'])}, {cpu['rel_change']:+.0%}): high is not the same as changed")
    return _check("already_high", "for", [f"m.{s}.cpu"], f"its CPU actually rose after the incident start ({cpu['rel_change']:+.0%})")


def _onset_check(s: str, root: str, onsets: dict) -> dict:
    if s not in onsets:
        return _check("onset", "against" if s != root else "neutral", [], "no sustained upward deviation detected in its metrics")
    first = min(onsets.values())
    verdict = "for" if onsets[s] - first < ONSET_NEAR_S else "neutral"
    return _check("onset", verdict, [f"o.{s}"], f"starts deviating at t{onsets[s]:+.0f}s (earliest candidate: t{first:+.0f}s)")


def _trace_checks(s: str, t: dict | None, candidates: list[str]) -> list[dict]:
    if not t:
        return []
    out = []
    victim_of = [c for c in t["degraded_callees"] if c in candidates]
    if victim_of:
        out.append(_check("victim", "against", [f"t.{s}>{c}" for c in victim_of],
                          f"its calls to {', '.join(victim_of)} got slower: looks like a downstream effect"))
    if t["self_degradation"] >= PROMOTE:
        out.append(_check("trace_self", "for", [f"s.{s}"],
                          f"calls into it slowed {t['in_change']:+.0%} while its own outbound calls did not"))
    elif t["explained_by_callee"]:
        out.append(_check("trace_self", "against", [f"s.{s}"], "its slowdown is matched by slower callees"))
    return out


def advocate_checks(s: str, root: str, top_score: float, f: dict, scores: dict, trace: dict,
                    candidates: list[str], is_obvious: bool) -> list[dict]:
    """Devil's-advocate checks for one hypothesis. verdict: 'for' | 'against' | 'neutral'."""
    info = scores[s]
    out = [_deviation_check(s, info, top_score, _signal_id(f, s, info["top_signal"]))]
    cpu = f["pack"][s]["metrics"].get("cpu")
    if is_obvious and cpu is not None:
        out.append(_already_high_check(s, cpu))
    onsets = {c: f["onsets"][c]["onset_s"] for c in candidates if f["onsets"].get(c, {}).get("onset_s") is not None}
    out.append(_onset_check(s, root, onsets))
    return out + _trace_checks(s, trace.get(s), candidates)


def confidence(root: str, order: list[str], scores: dict, checks: list[dict]) -> tuple[float, dict]:
    """Deterministic: half score separation, half share of decisive checks that favour the root."""
    s_root = scores[root]["score"]
    s_next = max((scores[s]["score"] for s in order[1:]), default=0.0)
    separation = s_root / (s_root + s_next) if s_root + s_next > 0 else 0.5
    votes = [c for c in checks if c["verdict"] != "neutral"]
    agreement = sum(c["verdict"] == "for" for c in votes) / len(votes) if votes else 0.5
    conf = min(0.99, max(0.05, 0.5 * separation + 0.5 * agreement))
    return round(conf, 3), {"separation": round(separation, 3), "agreement": round(agreement, 3),
                            "formula": "0.5 * score_root/(score_root+score_runner_up) + 0.5 * share of decisive checks in favour"}


def rank_case(f: dict, candidates: list[str], layers: Layers) -> dict:
    """Ranking only (fast path used by eval)."""
    candidates = [c for c in candidates if c in f["pack"]]
    scores = {s: score_service(f["pack"][s]) for s in candidates}
    base = sorted(candidates, key=lambda s: (-scores[s]["score"], s))
    trace_all = service_trace_summary(pd.DataFrame(f["edges"])) if f["edges"] else {}
    trace = {s: v for s, v in trace_all.items() if s in candidates}
    callees: dict[str, set[str]] = {}
    for e in f["edges"]:
        callees.setdefault(e["caller"], set()).add(e["callee"])
    locus = trace_locus(trace_all, callees)
    order, log = rerank(base, {s: v["score"] for s, v in scores.items()}, trace, f["onsets"], layers, locus, scores)
    return {"candidates": candidates, "scores": scores, "base": base, "trace": trace, "order": order, "log": log}


def investigate(f: dict, candidates: list[str], layers: Layers = DEFAULT_LAYERS, mode: str = "all") -> dict:
    r = rank_case(f, candidates, layers)
    candidates, scores, base, trace, order, layer_log = (r[k] for k in ("candidates", "scores", "base", "trace", "order", "log"))
    root = order[0]
    cpu_rank = sorted([s for s in candidates if s in f["cpu"]], key=lambda s: (-f["cpu"][s], s))
    obvious = cpu_rank[0] if cpu_rank else None
    top_score = scores[base[0]]["score"]
    items = evidence_items(f, candidates, trace)
    known = {i["id"] for i in items}

    hypotheses = []
    for s in dict.fromkeys(([obvious] if obvious else []) + order[:N_HYPOTHESES]):
        checks = advocate_checks(s, root, top_score, f, scores, trace, candidates, s == obvious)
        for c in checks:  # never cite an id that is not in the evidence list
            c["evidence"] = [e for e in c["evidence"] if e in known]
        hypotheses.append({
            "service": s, "rank": order.index(s) + 1, "base_rank": base.index(s) + 1,
            "score": scores[s]["score"], "top_signal": scores[s]["top_signal"],
            "is_obvious_suspect": s == obvious, "status": "confirmed" if s == root else "rejected",
            "checks": checks,
            "supporting": sorted({e for c in checks if c["verdict"] == "for" for e in c["evidence"]}),
            "refuting": sorted({e for c in checks if c["verdict"] == "against" for e in c["evidence"]}),
            "reason": _reason(s, root, checks, scores, layer_log),
        })
    root_h = next(h for h in hypotheses if h["service"] == root)
    conf, conf_parts = confidence(root, order, scores, root_h["checks"])
    fault, fault_reason, fault_ids = ft.infer_fault_type(root, f["pack"][root])
    detected = [s for s in base if scores[s]["score"] >= DETECT_MIN]
    return {
        "case_id": f["case_id"], "mode": mode, "layers": layers.name(),
        "window": {"start": f["t_start"], "inject_time": f["inject_time"], "end": f["t_end"]},
        "sources": {"metrics": True, "logs": f["has_logs"], "traces": f["has_traces"]},
        "incident": {"detected": bool(detected), "deviating_services": detected[:10], "n_deviating": len(detected),
                     "n_candidates": len(candidates)},
        "obvious_suspect": {"service": obvious, "basis": "highest mean CPU over the window",
                            "verdict": "accepted" if obvious == root else "rejected",
                            "evidence": [f"c.{obvious}"] if obvious else []},
        "hypotheses": hypotheses,
        "ranking": order, "base_ranking": base, "layer_log": layer_log,
        "diagnosis": {"root_cause": root, "fault_type": fault, "fault_reason": fault_reason,
                      "confidence": conf, "confidence_parts": conf_parts,
                      "evidence_chain": [e for e in _chain(root_h, fault_ids) if e in known][:6],
                      "recommendation": RECOMMENDATIONS[fault].format(s=root)},
        "explanation": _explain(obvious, root, hypotheses, fault_reason),
        "evidence": items,
        "graph": _graph(f, candidates, root, obvious, scores),
        "timeline": _timeline(f, candidates, root, obvious),
    }


def _reason(s, root, checks, scores, layer_log) -> str:
    if s == root:
        promo = layer_log.get("trace_promote")
        if promo and promo["service"] == s:
            return (f"traces localise the slowdown to {promo['deepest_slow']} and its direct callees, "
                    f"which rules out {promo['over']}; within that locus {s} has the strongest evidence "
                    f"(it was #{promo['from_rank']} on metrics and logs alone)")
        return "strongest deviation from its own baseline, not explained by any callee"
    against = [c["text"] for c in checks if c["verdict"] == "against"]
    if against:
        return "; ".join(against)
    return f"weaker evidence than {root} (score {scores[s]['score']:.3g} vs {scores[root]['score']:.3g})"


def _chain(root_h, fault_ids) -> list[str]:
    ids = [e for c in root_h["checks"] if c["verdict"] == "for" for e in c["evidence"]] + fault_ids
    return list(dict.fromkeys(ids))


def _explain(obvious, root, hyps, fault_reason) -> list[dict]:
    """List of {text, evidence} sentences; the UI renders them in order."""
    out = []
    oh = next((h for h in hyps if h["service"] == obvious), None)
    if oh:
        out.append({"text": f"Initial suspect: {obvious}, the service with the highest mean CPU.", "evidence": [f"c.{obvious}"]})
    alt = [h["service"] for h in hyps if h["service"] != obvious]
    out.append({"text": f"Alternative hypotheses examined: {', '.join(alt)}.", "evidence": []})
    if oh and obvious != root:
        out.append({"text": f"{obvious} rejected: {oh['reason']}.", "evidence": oh["refuting"]})
    elif oh:
        out.append({"text": f"{obvious} confirmed: here the obvious suspect really is the culprit.", "evidence": oh["supporting"]})
    for h in hyps:
        if h["service"] not in (obvious, root):
            out.append({"text": f"{h['service']} rejected: {h['reason']}.", "evidence": h["refuting"]})
    rh = next(h for h in hyps if h["service"] == root)
    out.append({"text": f"Root cause: {root}. {rh['reason'][0].upper() + rh['reason'][1:]}; {fault_reason}.",
                "evidence": rh["supporting"]})
    out.append({"text": "Onset order and trace slowdowns are evidence of propagation, not proof of causation.", "evidence": []})
    return out


def _ms(x):
    return x / 1000 if _isnum(x) else None


def _graph(f, candidates, root, obvious, scores) -> dict:
    if not f["edges"]:
        return {"available": False, "nodes": [], "edges": []}
    names = sorted({e["caller"] for e in f["edges"]} | {e["callee"] for e in f["edges"]})
    nodes = [{"id": n, "candidate": n in candidates, "root": n == root, "obvious": n == obvious,
              "score": scores[n]["score"] if n in scores else None,
              "onset_s": f["onsets"].get(n, {}).get("onset_s")} for n in names]
    edges = [{"id": f"t.{e['caller']}>{e['callee']}", "source": e["caller"], "target": e["callee"],
              "rel": e["rel"] if _isnum(e["rel"]) else None, "degraded": bool(e["degraded"]),
              "p50_before_ms": _ms(e["p50_before"]), "p50_after_ms": _ms(e["p50_after"])} for e in f["edges"]]
    return {"available": True, "nodes": nodes, "edges": edges}


def _timeline(f, candidates, root, obvious) -> list[dict]:
    ev = [{"t": 0.0, "service": None, "kind": "inject", "text": "incident window starts (inject_time)"}]
    for s in candidates:
        o = f["onsets"].get(s, {})
        if o.get("onset_s") is not None:
            ev.append({"t": o["onset_s"], "service": s, "kind": "onset", "metric": o["metric"],
                       "evidence": f"o.{s}", "root": s == root, "obvious": s == obvious,
                       "text": f"{s}: {o['metric']} leaves its baseline"})
    return sorted(ev, key=lambda e: (e["t"], e["service"] or ""))[:25]
