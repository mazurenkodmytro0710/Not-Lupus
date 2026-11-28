"""Re-ranking layers on top of the frozen evidence rule (src/scoring.py).

The base ranking is NEVER replaced; layers only reorder it, each behind a flag so it can
be A/B-tested on dev-30 (see docs/PROGRESS.md for which flags are on and why).
All thresholds were fixed before the first dev run.

Layers
- corroborate (C): a service accused only by log growth is ranked by
  max(metric, min(log, 2 x metric)); logs corroborate metric evidence but cannot accuse alone
  (retry storms in callers and fake error bursts are the main false leads on dev).
- victim (V): a service with a DEGRADED trace edge to a candidate callee that is ranked
  below it is moved directly below that callee ("it is slow because what it calls is slow").
- trace_promote (T): traces localise the fault to the deepest self-degraded service S plus its
  direct callees (trace_locus). If the base leader is outside that locus, the best-ranked
  locus member within the base top-K is moved to rank 1.
- onset (O): if the top-2 base scores are within ONSET_RATIO of each other and #2 started
  deviating at least ONSET_GAP_S seconds before #1, they swap.
"""

from __future__ import annotations

from dataclasses import dataclass

PROMOTE = 1.0
LOG_CORROBORATION = 2.0  # layer C: a log signal can at most multiply the metric signal by this
TOP_K = 3
ONSET_RATIO = 1.5
ONSET_GAP_S = 30.0


@dataclass(frozen=True)
class Layers:
    victim: bool = False
    trace_promote: bool = False
    onset: bool = False
    corroborate: bool = False

    def name(self) -> str:
        flags = (("C", self.corroborate), ("V", self.victim), ("T", self.trace_promote), ("O", self.onset))
        on = [k for k, v in flags if v]
        return "base" if not on else "+".join(on)


def corroborated_score(info: dict) -> float:
    """Layer C: logs corroborate but cannot accuse alone. score = max(metric, min(log, 2 * metric))."""
    m, lg = info["metric_score"], info["log_score"]
    return max(m, min(lg, LOG_CORROBORATION * m))


def apply_corroboration(order: list[str], infos: dict[str, dict]) -> tuple[list[str], list[dict]]:
    new = sorted(order, key=lambda s: (-corroborated_score(infos[s]), s))
    capped = [{"service": s, "log_score": infos[s]["log_score"], "metric_score": infos[s]["metric_score"]}
              for s in order[:5] if corroborated_score(infos[s]) < infos[s]["score"]]
    return new, capped


def apply_victim(order: list[str], trace: dict[str, dict]) -> tuple[list[str], list[dict]]:
    """One pass in base order. Mutual edges (s -> c and c -> s both degraded) are ignored:
    they say nothing about direction. Returns new order and a log of moves."""
    new, moves = list(order), []
    for s in order:
        info = trace.get(s)
        if not info:
            continue
        pos = new.index(s)
        below = [c for c in info["degraded_callees"]
                 if c in new and new.index(c) > pos and s not in trace.get(c, {}).get("degraded_callees", [])]
        if not below:
            continue
        target = max(below, key=new.index)
        new.remove(s)
        new.insert(new.index(target) + 1, s)
        moves.append({"service": s, "below": target, "reason": "degraded call edge to callee"})
    return new, moves


def trace_locus(trace_all: dict[str, dict], callees: dict[str, set[str]]) -> dict | None:
    """Where the traces localise the fault: the deepest self-degraded service S (inbound calls
    slower, own outbound calls not) plus S's direct callees. Callees are included because a
    network fault on a callee leaves the callee's own server spans flat and shows up in S."""
    scored = [(v["self_degradation"], s) for s, v in trace_all.items()]
    if not scored:
        return None
    best, s = max(scored, key=lambda x: (x[0], x[1]))
    if best < PROMOTE:
        return None
    return {"service": s, "self_degradation": best, "locus": sorted({s} | callees.get(s, set()))}


def apply_trace_promote(order: list[str], locus: dict | None) -> tuple[list[str], dict | None]:
    """If the base leader is outside the trace locus, promote the best-ranked locus member
    found within the base top-K. Otherwise the traces agree with the base ranking."""
    if not locus or not order or order[0] in locus["locus"]:
        return list(order), None
    pick = next((x for x in order[:TOP_K] if x in locus["locus"]), None)
    if pick is None:
        return list(order), None
    new = [pick] + [x for x in order if x != pick]
    return new, {"service": pick, "from_rank": order.index(pick) + 1, "over": order[0],
                 "deepest_slow": locus["service"], "self_degradation": locus["self_degradation"],
                 "locus": locus["locus"]}


def apply_onset(order: list[str], scores: dict[str, float], onsets: dict[str, dict]) -> tuple[list[str], dict | None]:
    if len(order) < 2:
        return list(order), None
    a, b = order[0], order[1]
    sa, sb = scores.get(a, 0.0), scores.get(b, 0.0)
    oa, ob = (onsets.get(a) or {}).get("onset_s"), (onsets.get(b) or {}).get("onset_s")
    if sb <= 0 or sa > ONSET_RATIO * sb or ob is None:
        return list(order), None
    if oa is not None and oa - ob < ONSET_GAP_S:
        return list(order), None
    return [b, a] + order[2:], {"service": b, "over": a, "onset_s": ob, "other_onset_s": oa}


def rerank(base_order: list[str], scores: dict[str, float], trace: dict[str, dict],
           onsets: dict[str, dict], layers: Layers, locus: dict | None = None,
           infos: dict[str, dict] | None = None) -> tuple[list[str], dict]:
    order, log = list(base_order), {"trace_locus": locus}
    if layers.corroborate and infos:
        order, log["log_capped"] = apply_corroboration(order, infos)
    if layers.victim and trace:
        order, log["victim_moves"] = apply_victim(order, trace)
    if layers.trace_promote:
        order, log["trace_promote"] = apply_trace_promote(order, locus)
    if layers.onset:
        order, log["onset_swap"] = apply_onset(order, scores, onsets)
    return order, log
