"""Corruption functions: deterministic, non-mutating, and doing what they claim."""

import numpy as np
import pandas as pd
import pytest

from src.engine import noise

INJECT = 1_000


def _case():
    t = np.arange(INJECT - 300, INJECT + 300)
    m = pd.DataFrame({"time": t, "a_cpu": np.linspace(1, 2, t.size), "b_cpu": np.ones(t.size), "b_mem": np.ones(t.size) * 1e7})
    logs = pd.DataFrame({"timestamp": t[::10], "container_name": "a", "message": "ok"})
    return {"case_id": "x", "metrics": m, "logs": logs, "traces": pd.DataFrame({"spanID": ["1"]}), "inject_time": INJECT}


@pytest.mark.parametrize("name", list(noise.PERTURBATIONS))
def test_perturbations_do_not_mutate_input_and_are_deterministic(name):
    case = _case()
    snapshot = case["metrics"].copy()
    a = noise.PERTURBATIONS[name](case, np.random.default_rng(1))
    b = noise.PERTURBATIONS[name](_case(), np.random.default_rng(1))
    pd.testing.assert_frame_equal(case["metrics"], snapshot)
    pd.testing.assert_frame_equal(a["metrics"], b["metrics"])
    assert a["inject_time"] == b["inject_time"]


def test_missing_values_blanks_about_the_configured_share():
    m = noise.missing_values(_case(), np.random.default_rng(0))["metrics"]
    share = m.drop(columns="time").isna().to_numpy().mean()
    assert abs(share - noise.MISSING_SHARE) < 0.05
    assert m["time"].notna().all()


def test_missing_sources_drops_logs_and_traces():
    c = noise.missing_sources(_case(), np.random.default_rng(0))
    assert c["logs"] is None and c["traces"] is None


def test_outliers_create_spikes():
    base = _case()["metrics"]["a_cpu"].max()
    m = noise.outliers(_case(), np.random.default_rng(0))["metrics"]
    assert m.drop(columns="time").to_numpy().max() > base


def test_inject_jitter_moves_inject_time_by_configured_amount():
    c = noise.inject_jitter(_case(), np.random.default_rng(0))
    assert abs(c["inject_time"] - INJECT) == noise.INJECT_JITTER_S


def test_delayed_telemetry_shifts_some_series():
    c = noise.delayed_telemetry(_case(), np.random.default_rng(0))
    assert c["metrics"].drop(columns="time").isna().sum().sum() >= noise.DELAY_S


def test_red_herring_adds_cpu_burst_and_error_logs_on_decoy_only():
    c = noise.red_herring(_case(), np.random.default_rng(0), "b")
    m = c["metrics"]
    burst = (m["time"] >= INJECT) & (m["time"] < INJECT + noise.HERRING_S)
    assert (m.loc[burst, "b_cpu"] > 1).all() and (m.loc[~burst, "b_cpu"] == 1).all()
    assert (c["metrics"]["a_cpu"] == _case()["metrics"]["a_cpu"]).all()
    fake = c["logs"][c["logs"]["container_name"] == "b"]
    assert len(fake) == noise.HERRING_LOG_LINES and fake["message"].str.contains("ERROR").all()
