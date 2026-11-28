"""Rank candidate services by the evidence pack (src/evidence.py). No LLM.

RULE (fixed before the first evaluation run; identical for every case,
no per-case or per-fault-type tuning):

1. metric_score(s) = the largest relative INCREASE among the service's metric
   deltas, i.e. max over metrics m of max(0, rel_change(s, m)).
   Decreases are ignored. Metrics that are missing or NaN contribute nothing.
2. log_score(s) = the largest relative growth among the service's top log
   templates in the evidence pack, i.e. max over templates t of
   max(0, after(t) - before(t)) / max(before(t), LOG_FLOOR), LOG_FLOOR = 10 lines.
   A service with no logs has log_score 0.
3. score(s) = max(metric_score(s), log_score(s)): the single strongest signal wins.
4. Rank by score descending; ties are broken by service name ascending.

Intuition: the injected service deviates most from its own pre-injection
baseline, while services that are merely affected deviate less in relative terms.
"""

from __future__ import annotations

LOG_FLOOR = 10


def metric_score(service_evidence: dict) -> tuple[float, str | None]:
    best, why = 0.0, None
    for metric, d in service_evidence.get("metrics", {}).items():
        if d["rel_change"] > best:
            best, why = d["rel_change"], f"metric:{metric}"
    return best, why


def log_score(service_evidence: dict) -> tuple[float, str | None]:
    logs = service_evidence.get("logs")
    best, why = 0.0, None
    if not logs:
        return best, why
    for t in logs["top_templates"]:
        growth = max(0, t["after"] - t["before"]) / max(t["before"], LOG_FLOOR)
        if growth > best:
            best, why = growth, f"log:{t['template']}"
    return best, why


def score_service(service_evidence: dict) -> dict:
    m, m_why = metric_score(service_evidence)
    l, l_why = log_score(service_evidence)
    if l > m:
        return {"score": l, "metric_score": m, "log_score": l, "top_signal": l_why}
    return {"score": m, "metric_score": m, "log_score": l, "top_signal": m_why}


def rank_by_evidence(pack: dict) -> list[tuple[str, dict]]:
    """pack: {service: evidence}. Returns [(service, score_info), ...] best first."""
    scored = [(s, score_service(ev)) for s, ev in pack.items()]
    return sorted(scored, key=lambda x: (-x[1]["score"], x[0]))
