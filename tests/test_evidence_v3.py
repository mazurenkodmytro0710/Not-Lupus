import re

import numpy as np
import pandas as pd
import pytest

from src import evidence as v2
from src import evidence_v3 as v3


@pytest.mark.parametrize("token", ["12.3ms", "450µs", "450μs", "1s", "2.919187ms", "986.904µs",
                                   "1m2.5s", "3h", "15ns", "7us", "12 ms", "450 µs"])
def test_duration_tokens_are_masked(token):
    miner = v3.new_miner()
    out = miner.add_log_message(f"method=GetUsers took={token} result=1")
    assert out["template_mined"] == "method=GetUsers took=<DUR> result=<NUM>"


@pytest.mark.parametrize("text", ["5min", "10users", "3sec", "65ab84f3524fc800019faa97", "v1.2", "HTTP/1.1"])
def test_non_durations_are_not_masked_as_dur(text):
    assert not re.search(v3.DURATION, text), text


def test_took_us_and_ms_map_to_the_same_template():
    before = [f"ts=2024-01-20T08:3{i}:57Z caller=middlewares.go:75 method=GetUsers id=65ab87b1524fc800019fb2f8 "
              f"result=1 took={1 + i * 0.37:.6f}ms" for i in range(6)]
    after = [f"ts=2024-01-20T08:4{i}:57Z caller=middlewares.go:75 method=GetUsers id=65ab87b1524fc800019fb2f8 "
             f"result=1 took={500 + i * 41.3:.3f}µs" for i in range(6)]
    out = v3.template_deltas(before + after, [False] * 6 + [True] * 6)
    assert out["n_templates"] == 1
    t = out["top_templates"][0]
    assert "took=<DUR>" in t["template"]
    assert (t["before"], t["after"], t["delta"]) == (6, 6, 0)


def test_unit_change_no_longer_creates_a_new_template_after_generalisation():
    # Mirrors the ss `user` service: before the incident a mix of 6-token lines has
    # generalised the cluster to "ts caller <*> <*> <*> took=<NUM>ms"; after it, GetCards
    # answers in microseconds. With v2 masking only 2 of 6 tokens match (< 0.4 similarity)
    # and a new template appears with 0 lines before; with <DUR> it joins the old one.
    before = []
    for i in range(30):
        if i % 2:
            before.append(f"ts=2024-01-20T08:31:{i:02d}Z caller=middlewares.go:46 method=Register "
                          f"username=u{i}x email=u{i}x@mail.com took={1 + i / 10:.4f}ms")
        else:
            before.append(f"ts=2024-01-20T08:31:{i:02d}Z caller=middlewares.go:75 method=GetUsers "
                          f"id=65ab87b1524fc800019fb2{i:02x} result=1 took={1 + i / 10:.4f}ms")
    after = [f"ts=2024-01-20T08:45:{i:02d}Z caller=middlewares.go:134 method=GetCards "
             f"id=65ab8808524fc800019fb4{i:02x} result=1 took={900 + i:.3f}µs" for i in range(30)]
    flags = [False] * 30 + [True] * 30
    new_in_v2 = [t for t in v2.template_deltas(before + after, flags, top_k=50)["top_templates"] if t["before"] == 0]
    new_in_v3 = [t for t in v3.template_deltas(before + after, flags, top_k=50)["top_templates"] if t["before"] == 0]
    assert new_in_v2 and new_in_v2[0]["after"] == 30  # the v2 flaw
    assert not new_in_v3


def _case(log_ts, service="svc", with_metrics_nan=False):
    t = np.arange(0, 1441)
    metrics = pd.DataFrame({"time": t, f"{service}_cpu": np.where(t < 720, 1.0, 3.0),
                            f"{service}_latency-90": np.where(t < 720, 0.01, 0.05)})
    logs = None if log_ts is None else pd.DataFrame(
        {"timestamp": log_ts, "container_name": service, "message": [f"req {i} ok" for i in range(len(log_ts))]})
    return {"case_id": "synthetic", "metrics": metrics, "logs": logs, "inject_time": 720}


def test_full_pre_window_coverage_keeps_logs():
    ev = v3.evidence_pack(_case(list(range(0, 1441, 30))), ["svc"])["svc"]
    assert ev["logs_unavailable"] is None and ev["logs"]["coverage"] == 1.0


def test_low_coverage_sets_log_signal_to_zero():
    ts = list(range(540, 1441, 10))  # pre-window rows only in the last 3 of 12 minutes
    ev = v3.evidence_pack(_case(ts), ["svc"])["svc"]
    assert ev["logs"] is None
    assert ev["logs_unavailable"]["coverage"] == pytest.approx(3 / 12, abs=1e-3)
    assert "< 50%" in ev["logs_unavailable"]["reason"]


def test_no_pre_injection_rows():
    ev = v3.evidence_pack(_case(list(range(800, 1441, 5))), ["svc"])["svc"]
    assert ev["logs"] is None and ev["logs_unavailable"]["reason"] == "no log rows before inject_time"


def test_threshold_boundary_is_inclusive_at_50_percent():
    ts = [m * 60 + 1 for m in range(6, 12)] + list(range(720, 1441, 60))  # 6 of 12 buckets
    ev = v3.evidence_pack(_case(ts), ["svc"])["svc"]
    assert ev["logs_unavailable"] is None and ev["logs"]["coverage"] == 0.5


def test_metric_part_identical_to_v2():
    case = _case(list(range(0, 1441, 30)))
    p2 = v2.evidence_pack(case, ["svc"])["svc"]
    p3 = v3.evidence_pack(case, ["svc"])["svc"]
    assert p2["metrics"] == p3["metrics"] and p2["missing_metrics"] == p3["missing_metrics"]
