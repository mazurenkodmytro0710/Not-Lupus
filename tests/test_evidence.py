import numpy as np
import pandas as pd
import pytest

from src.evidence import FLOOR, metric_deltas, relative_change, template_deltas


def test_relative_change_uses_floor_for_near_zero_baseline():
    assert relative_change(2.0, 3.0, floor=0.1) == pytest.approx(0.5)
    assert relative_change(0.0, 0.5, floor=1.0) == pytest.approx(0.5)  # floor, not /0
    assert relative_change(-2.0, -1.0, floor=0.1) == pytest.approx(0.5)  # |before|


def test_metric_deltas_before_after_skip_nan():
    metrics = pd.DataFrame({
        "time": [1, 2, 3, 4],
        "svc_cpu": [1.0, np.nan, 3.0, 5.0],        # before mean 1.0, after mean 4.0
        "svc_error": [0.0, 0.0, 2.0, 2.0],         # before 0 -> floor 1.0
        "svc_mem": [np.nan, np.nan, 5e6, 5e6],     # before all NaN -> skipped
        "other_cpu": [100.0, 100.0, 100.0, 100.0], # other service, ignored
    })
    ev = metric_deltas(metrics, inject_time=3, service="svc")

    assert ev["metrics"]["cpu"] == {"before": 1.0, "after": 4.0, "rel_change": pytest.approx(3.0 / max(1.0, FLOOR["cpu"]))}
    assert ev["metrics"]["error"]["rel_change"] == pytest.approx(2.0 / FLOOR["error"])
    assert "mem" not in ev["metrics"]
    assert "mem" in ev["missing_metrics"]
    assert "latency-50" in ev["missing_metrics"]  # column absent


def test_template_deltas_counts_per_window():
    messages = [
        "user 1 logged in",
        "user 2 logged in",
        "user 3 logged in",
        "connection to 10.0.0.1:5432 failed",
        "connection to 10.0.0.2:5432 failed",
        "connection to 10.0.0.3:5432 failed",
    ]
    is_after = [False, False, True, True, True, True]
    out = template_deltas(messages, is_after, top_k=5)

    assert out["n_before"] == 2 and out["n_after"] == 4
    assert out["n_templates"] == 2
    top = out["top_templates"][0]
    assert top["template"] == "connection to <IP> failed"
    assert (top["before"], top["after"], top["delta"]) == (0, 3, 3)
    login = out["top_templates"][1]
    assert login["template"] == "user <NUM> logged in"
    assert (login["before"], login["after"], login["delta"]) == (2, 1, -1)
