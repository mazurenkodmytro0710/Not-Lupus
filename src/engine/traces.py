"""Caller -> callee edge statistics from RE2 traces (Online Boutique, Train Ticket).

Sock Shop (re2ss) has no traces.parquet; every function here then returns None/empty
and the trace-based layers switch themselves off.

Columns used (verified in RE2): spanID, parentSpanID, serviceName, startTimeMillis,
duration (microseconds), statusCode (0 = ok).

An edge caller -> callee exists when a span of `callee` has a parent span of a
different service `caller`. For each edge and window (before / after inject_time):
span count, median and p90 duration, error share (statusCode != 0).

Trace service names are mapped onto metric service names when they differ only by a
"service" suffix (OB: trace "frontendservice" == metric "frontend").
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

COLUMNS = ["spanID", "parentSpanID", "serviceName", "startTimeMillis", "duration", "statusCode"]
DURATION_FLOOR_US = 1_000  # 1 ms: protects rel change from near-zero baselines
MIN_SPANS = 10             # both windows need at least this many spans for an edge to count
DEGRADED = 0.5             # edge degraded when p50 or p90 grows by >= 50 %


def load_traces(case_dir: str | Path) -> pd.DataFrame | None:
    path = Path(case_dir) / "traces.parquet"
    if not path.exists():
        return None
    return pd.read_parquet(path, columns=COLUMNS)


def normalize_name(name: str, metric_services: set[str]) -> str:
    if name in metric_services:
        return name
    if name.endswith("service") and name[: -len("service")] in metric_services:
        return name[: -len("service")]
    return name


def _rel(before: float, after: float) -> float:
    return float((after - before) / max(before, DURATION_FLOOR_US))


def edge_stats(traces: pd.DataFrame | None, inject_time: int, metric_services: set[str]) -> pd.DataFrame:
    """One row per caller -> callee edge; empty frame when there are no traces."""
    cols = ["caller", "callee", "n_before", "n_after", "p50_before", "p50_after", "p90_before",
            "p90_after", "err_before", "err_after", "rel_p50", "rel_p90", "rel", "degraded"]
    if traces is None or traces.empty:
        return pd.DataFrame(columns=cols)
    names = {n: normalize_name(n, metric_services) for n in traces["serviceName"].dropna().unique()}
    spans = traces.assign(service=traces["serviceName"].map(names))
    parents = spans[["spanID", "service"]].rename(columns={"spanID": "parentSpanID", "service": "caller"})
    e = spans.merge(parents, on="parentSpanID", how="inner")
    e = e[e["caller"] != e["service"]]
    e = e.assign(after=e["startTimeMillis"] >= inject_time * 1000,
                 err=e["statusCode"].fillna(0) != 0,
                 duration=e["duration"].astype("float64"))
    g = e.groupby(["caller", "service", "after"])
    agg = pd.DataFrame({
        "n": g.size(),
        "p50": g["duration"].median(),
        "p90": g["duration"].quantile(0.9),
        "err": g["err"].mean(),
    }).unstack("after")
    rows = []
    for (caller, callee), r in agg.iterrows():
        get = lambda k, a: r.get((k, a), np.nan)  # noqa: E731
        nb, na = get("n", False), get("n", True)
        nb = 0 if pd.isna(nb) else int(nb)
        na = 0 if pd.isna(na) else int(na)
        row = {"caller": caller, "callee": callee, "n_before": nb, "n_after": na,
               "p50_before": get("p50", False), "p50_after": get("p50", True),
               "p90_before": get("p90", False), "p90_after": get("p90", True),
               "err_before": get("err", False), "err_after": get("err", True)}
        if nb >= MIN_SPANS and na >= MIN_SPANS:
            row["rel_p50"] = _rel(row["p50_before"], row["p50_after"])
            row["rel_p90"] = _rel(row["p90_before"], row["p90_after"])
            err_jump = float(row["err_after"] - row["err_before"])
            row["rel"] = max(row["rel_p50"], row["rel_p90"], err_jump * 10)
        else:
            row["rel_p50"] = row["rel_p90"] = row["rel"] = np.nan
        row["degraded"] = bool(row["rel"] >= DEGRADED) if not pd.isna(row["rel"]) else False
        rows.append(row)
    return pd.DataFrame(rows, columns=cols)


def service_trace_summary(edges: pd.DataFrame) -> dict[str, dict]:
    """Per service: strongest inbound / outbound edge change and the derived self-degradation.

    self_degradation(s) = inbound change of s when s's callees do not explain it, i.e. the
    strongest outbound change is below half of the inbound change; otherwise 0 (victim pattern).
    """
    valid = edges[edges["rel"].notna()]
    services = set(edges["caller"]) | set(edges["callee"])
    out = {}
    for s in services:
        inn = valid[valid["callee"] == s]
        outg = valid[valid["caller"] == s]
        in_change = float(inn["rel"].max()) if not inn.empty else None
        out_change = float(outg["rel"].max()) if not outg.empty else 0.0
        explained = in_change is not None and out_change >= 0.5 * in_change
        self_deg = 0.0 if in_change is None or explained else max(0.0, in_change)
        out[s] = {"in_change": in_change, "out_change": out_change,
                  "self_degradation": self_deg, "explained_by_callee": bool(explained),
                  "degraded_callees": sorted(outg.loc[outg["degraded"], "callee"]),
                  "degraded_callers": sorted(inn.loc[inn["degraded"], "caller"])}
    return out
