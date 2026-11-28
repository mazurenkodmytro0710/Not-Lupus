from pathlib import Path

import pandas as pd
import pytest

from src.loader import load_case

CASE_DIR = Path(__file__).resolve().parent.parent / "data" / "re2ob_checkoutservice_cpu_1"


@pytest.mark.skipif(not CASE_DIR.is_dir(), reason="RE2 data not present in data/")
def test_load_case_returns_expected_keys():
    case = load_case(CASE_DIR)

    assert set(case) == {"case_id", "metrics", "logs", "traces", "inject_time", "ground_truth"}
    assert case["case_id"] == "re2ob_checkoutservice_cpu_1"

    assert isinstance(case["metrics"], pd.DataFrame)
    assert "time" in case["metrics"].columns
    assert isinstance(case["logs"], pd.DataFrame)
    assert {"timestamp", "container_name", "message"} <= set(case["logs"].columns)
    assert case["traces"] is None  # not requested

    assert isinstance(case["inject_time"], int)
    assert case["metrics"]["time"].min() <= case["inject_time"] <= case["metrics"]["time"].max()

    assert case["ground_truth"] == {
        "system": "ob",
        "service": "checkoutservice",
        "fault": "cpu",
        "run": 1,
        "source": "case_dir_name",
    }
