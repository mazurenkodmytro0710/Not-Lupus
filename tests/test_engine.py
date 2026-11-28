"""Engine unit tests on synthetic data (no RE2 download needed)."""

import numpy as np
import pandas as pd
import pytest

from src.engine.fault_type import infer_fault_type
from src.engine.investigate import confidence, investigate
from src.engine.onset import metric_onset, service_onsets
from src.engine.rank import Layers, apply_onset, apply_trace_promote, apply_victim, rerank, trace_locus
from src.engine.traces import edge_stats, normalize_name, service_trace_summary

INJECT = 1_000


# ---------------------------------------------------------------- traces

def _spans(caller_dur_before, caller_dur_after, callee_dur_before, callee_dur_after, n=20):
    """frontend -> checkout spans; before / after inject."""
    rows = []
    for i in range(n):
        for after, cd, kd in ((False, caller_dur_before, callee_dur_before), (True, caller_dur_after, callee_dur_after)):
            t = (INJECT + 10 + i) * 1000 if after else (INJECT - 100 + i) * 1000
            pid, cid = f"p{i}{after}", f"c{i}{after}"
            rows.append({"spanID": pid, "parentSpanID": "root", "serviceName": "frontendservice",
                         "startTimeMillis": t, "duration": cd, "statusCode": 0})
            rows.append({"spanID": cid, "parentSpanID": pid, "serviceName": "checkoutservice",
                         "startTimeMillis": t, "duration": kd, "statusCode": 0})
    return pd.DataFrame(rows)


def test_normalize_name_strips_service_suffix_only_when_metric_name_exists():
    assert normalize_name("frontendservice", {"frontend"}) == "frontend"
    assert normalize_name("checkoutservice", {"checkoutservice"}) == "checkoutservice"
    assert normalize_name("fooservice", {"bar"}) == "fooservice"


def test_edge_stats_marks_slow_edge_degraded():
    edges = edge_stats(_spans(50_000, 60_000, 10_000, 100_000), INJECT, {"frontend", "checkoutservice"})
    row = edges.iloc[0]
    assert (row["caller"], row["callee"]) == ("frontend", "checkoutservice")
    assert row["n_before"] == row["n_after"] == 20
    assert row["rel"] == pytest.approx(9.0)
    assert row["degraded"]


def test_edge_stats_empty_without_traces():
    assert edge_stats(None, INJECT, {"a"}).empty


def test_edge_below_min_spans_is_not_scored():
    edges = edge_stats(_spans(1, 1, 10_000, 100_000, n=3), INJECT, {"frontend", "checkoutservice"})
    assert np.isnan(edges.iloc[0]["rel"]) and not edges.iloc[0]["degraded"]


def _edge(caller, callee, rel):
    return {"caller": caller, "callee": callee, "rel": rel, "degraded": rel >= 0.5}


def test_trace_summary_self_degradation_vs_explained_by_callee():
    edges = pd.DataFrame([_edge("fe", "a", 10.0), _edge("a", "b", 0.1), _edge("fe", "c", 4.0), _edge("c", "d", 3.0)])
    s = service_trace_summary(edges)
    assert s["a"]["self_degradation"] == 10.0 and not s["a"]["explained_by_callee"]
    assert s["c"]["explained_by_callee"] and s["c"]["self_degradation"] == 0.0
    assert s["c"]["degraded_callees"] == ["d"]


# ---------------------------------------------------------------- rank layers

def test_trace_locus_includes_direct_callees():
    trace = {"a": {"self_degradation": 5.0}, "b": {"self_degradation": 0.0}}
    loc = trace_locus(trace, {"a": {"leaf"}})
    assert loc["service"] == "a" and loc["locus"] == ["a", "leaf"]
    assert trace_locus({"a": {"self_degradation": 0.2}}, {}) is None


def test_trace_promote_moves_locus_member_from_top_k():
    loc = {"service": "a", "self_degradation": 5.0, "locus": ["a"]}
    order, log = apply_trace_promote(["x", "y", "a", "z"], loc)
    assert order == ["a", "x", "y", "z"] and log["from_rank"] == 3


def test_trace_promote_keeps_leader_inside_locus_and_ignores_outside_top_k():
    loc = {"service": "a", "self_degradation": 5.0, "locus": ["a", "x"]}
    assert apply_trace_promote(["x", "a"], loc)[1] is None
    far = {"service": "a", "self_degradation": 5.0, "locus": ["a"]}
    assert apply_trace_promote(["x", "y", "z", "a"], far) == (["x", "y", "z", "a"], None)


def test_victim_moves_caller_below_degraded_callee_and_ignores_mutual_edges():
    trace = {"fe": {"degraded_callees": ["db"]}, "db": {"degraded_callees": []}}
    order, moves = apply_victim(["fe", "x", "db"], trace)
    assert order == ["x", "db", "fe"] and moves[0]["below"] == "db"
    mutual = {"a": {"degraded_callees": ["b"]}, "b": {"degraded_callees": ["a"]}}
    assert apply_victim(["a", "b"], mutual)[0] == ["a", "b"]


def test_onset_swap_only_when_close_scores_and_clearly_earlier():
    on = {"a": {"onset_s": 100.0}, "b": {"onset_s": 5.0}}
    assert apply_onset(["a", "b"], {"a": 2.0, "b": 1.5}, on)[0] == ["b", "a"]
    assert apply_onset(["a", "b"], {"a": 10.0, "b": 1.0}, on)[0] == ["a", "b"]


def test_rerank_with_no_layers_returns_base():
    order, _ = rerank(["a", "b"], {"a": 1, "b": 0.5}, {}, {}, Layers())
    assert order == ["a", "b"]


# ---------------------------------------------------------------- onset

def test_metric_onset_detects_step_after_injection():
    t = np.arange(INJECT - 600, INJECT + 600, dtype=float)
    rng = np.random.default_rng(0)
    v = 1.0 + 0.01 * rng.standard_normal(t.size)
    v[t >= INJECT + 40] += 5.0
    assert metric_onset(t, v, INJECT, floor=0.1) == pytest.approx(40, abs=5)


def test_metric_onset_none_for_flat_series():
    t = np.arange(INJECT - 600, INJECT + 600, dtype=float)
    assert metric_onset(t, np.ones(t.size), INJECT, floor=0.1) is None


def test_service_onsets_picks_earliest_metric():
    t = np.arange(INJECT - 300, INJECT + 300)
    m = pd.DataFrame({"time": t, "a_cpu": np.where(t >= INJECT + 60, 5.0, 1.0),
                      "a_mem": np.where(t >= INJECT + 10, 5e7, 1e7)})
    o = service_onsets(m, INJECT, ["a"])["a"]
    assert o["metric"] == "mem" and o["onset_s"] < 30


# ---------------------------------------------------------------- fault type

def _ev(**rel):
    return {"metrics": {k.replace("_", "-"): {"before": 1, "after": 1, "rel_change": v} for k, v in rel.items()},
            "logs": None}


@pytest.mark.parametrize("rel,expected", [
    ({"diskio": 1e5, "cpu": 5, "mem": 2}, "disk"),
    ({"cpu": 50, "mem": 3, "socket": 0.2}, "mem"),
    ({"cpu": 20, "mem": 0.1, "socket": 1.5}, "socket"),
    ({"cpu": 20, "mem": 0.5, "socket": 0.2}, "cpu"),
    ({"cpu": 0.1, "latency_90": 40, "socket": 5}, "loss"),
    ({"cpu": 0.1, "latency_90": 40, "socket": 0.1}, "delay"),
])
def test_fault_type_signatures(rel, expected):
    assert infer_fault_type("s", _ev(**rel))[0] == expected


# ---------------------------------------------------------------- investigation

def synthetic_features():
    def ev(**rel):
        return {"metrics": {m: {"before": 1.0, "after": 1.0 + r, "rel_change": r} for m, r in rel.items()},
                "logs": None, "missing_metrics": []}
    return {
        "case_id": "synthetic", "inject_time": INJECT, "t_start": INJECT - 600, "t_end": INJECT + 600,
        "services": ["frontend", "db", "cache"], "has_logs": False, "has_traces": True,
        "pack": {"frontend": ev(cpu=0.05, **{"latency-90": 3.0}), "db": ev(cpu=8.0), "cache": ev(cpu=0.1)},
        "cpu": {"frontend": 9.0, "db": 1.0, "cache": 0.5},
        "onsets": {"frontend": {"onset_s": 40.0, "metric": "latency-90"}, "db": {"onset_s": 5.0, "metric": "cpu"},
                   "cache": {"onset_s": None, "metric": None}},
        "edges": [{"caller": "frontend", "callee": "db", "n_before": 50, "n_after": 50, "p50_before": 1e4,
                   "p50_after": 5e4, "p90_before": 2e4, "p90_after": 9e4, "err_before": 0, "err_after": 0,
                   "rel_p50": 4.0, "rel_p90": 3.5, "rel": 4.0, "degraded": True}],
    }


def test_investigation_rejects_obvious_suspect_with_cited_evidence():
    inv = investigate(synthetic_features(), ["frontend", "db", "cache"])
    assert inv["obvious_suspect"]["service"] == "frontend"
    assert inv["diagnosis"]["root_cause"] == "db"
    assert inv["obvious_suspect"]["verdict"] == "rejected"
    fe = next(h for h in inv["hypotheses"] if h["service"] == "frontend")
    assert fe["status"] == "rejected" and fe["refuting"]
    known = {e["id"] for e in inv["evidence"]}
    cited = {e for h in inv["hypotheses"] for e in h["supporting"] + h["refuting"]}
    cited |= {e for s in inv["explanation"] for e in s["evidence"]} | set(inv["diagnosis"]["evidence_chain"])
    assert cited <= known, cited - known
    assert 0.05 <= inv["diagnosis"]["confidence"] <= 0.99
    assert inv["graph"]["available"] and inv["timeline"][0]["kind"] == "inject"


def test_investigation_can_accept_obvious_suspect():
    f = synthetic_features()
    f["cpu"] = {"frontend": 1.0, "db": 9.0, "cache": 0.5}
    inv = investigate(f, ["frontend", "db", "cache"])
    assert inv["obvious_suspect"]["service"] == "db"
    assert inv["obvious_suspect"]["verdict"] == "accepted"


def test_confidence_is_deterministic_and_bounded():
    scores = {"a": {"score": 9.0}, "b": {"score": 1.0}}
    checks = [{"verdict": "for"}, {"verdict": "for"}, {"verdict": "against"}, {"verdict": "neutral"}]
    c1, parts = confidence("a", ["a", "b"], scores, checks)
    assert c1 == confidence("a", ["a", "b"], scores, checks)[0]
    assert parts["separation"] == 0.9 and parts["agreement"] == pytest.approx(0.667, abs=1e-3)


def test_corroboration_caps_log_only_accusation():
    from src.engine.rank import apply_corroboration, corroborated_score
    infos = {"loud": {"score": 30.0, "metric_score": 0.1, "log_score": 30.0},
             "real": {"score": 8.0, "metric_score": 8.0, "log_score": 0.0}}
    assert corroborated_score(infos["loud"]) == pytest.approx(0.2)
    order, capped = apply_corroboration(["loud", "real"], infos)
    assert order == ["real", "loud"] and capped[0]["service"] == "loud"


def test_corroboration_keeps_log_signal_backed_by_metrics():
    from src.engine.rank import corroborated_score
    assert corroborated_score({"score": 5.0, "metric_score": 3.0, "log_score": 5.0}) == 5.0


def test_baselines_rank_the_service_with_the_largest_post_incident_z():
    from src.engine.baselines import rank_services
    t = np.arange(INJECT - 100, INJECT + 100)
    rng = np.random.default_rng(0)
    m = pd.DataFrame({"time": t, "a_cpu": 1 + 0.1 * rng.standard_normal(t.size), "b_cpu": 1 + 0.1 * rng.standard_normal(t.size)})
    m.loc[m["time"] >= INJECT, "b_cpu"] += 5
    for method in ("nsigma", "baro"):
        assert rank_services(m, INJECT, ["a", "b"], method)[0] == "b"
    with pytest.raises(ValueError):
        rank_services(m, INJECT, ["a"], "bogus")


def test_baselines_use_signed_z_and_drop_constant_columns():
    from src.engine.baselines import column_scores
    t = np.arange(INJECT - 100, INJECT + 100)
    rng = np.random.default_rng(1)
    m = pd.DataFrame({"time": t,
                      "drop_cpu": np.where(t >= INJECT, 0.0, 5.0) + 0.1 * rng.standard_normal(t.size),
                      "flat_cpu": np.ones(t.size),
                      "idle_diskio": np.where((t >= INJECT) & (t % 50 == 0), 1e6, 0.0)})
    sc = column_scores(m, INJECT, robust=True)
    assert sc["drop_cpu"] < 0            # a drop is not an anomaly for max(signed z)
    assert "flat_cpu" not in sc          # constant in a window -> dropped (RCAEval preprocess)
    assert "idle_diskio" not in sc       # constant (all zero) before the incident -> dropped
