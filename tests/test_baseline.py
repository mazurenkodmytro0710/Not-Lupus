import numpy as np
import pandas as pd

from src.baseline import predict, rank_services_by_cpu


def test_rank_by_mean_cpu_ignoring_nan():
    metrics = pd.DataFrame({
        "time": [1, 2, 3, 4],
        "a_cpu": [1.0, 1.0, 1.0, 1.0],            # mean 1.0
        "b_cpu": [5.0, np.nan, np.nan, 5.0],      # NaN skipped -> mean 5.0
        "c_cpu": [2.0, 2.0, 2.0, 2.0],            # mean 2.0
        "d_cpu": [np.nan] * 4,                    # all NaN -> ranked last
        "b_mem": [100.0, 100.0, 100.0, 100.0],    # not a CPU column, ignored
    })
    assert rank_services_by_cpu(metrics) == ["b", "c", "a", "d"]
    assert predict(metrics) == "b"


def test_ties_broken_by_service_name():
    metrics = pd.DataFrame({"time": [1, 2], "zeta_cpu": [3.0, 3.0], "alpha_cpu": [3.0, 3.0]})
    assert rank_services_by_cpu(metrics) == ["alpha", "zeta"]


def test_no_cpu_columns():
    metrics = pd.DataFrame({"time": [1, 2], "a_mem": [1.0, 2.0]})
    assert rank_services_by_cpu(metrics) == []
    assert predict(metrics) is None


def test_candidate_restriction():
    metrics = pd.DataFrame({"time": [1, 2], "redis_cpu": [9.0, 9.0], "a_cpu": [1.0, 1.0], "b_cpu": [2.0, 2.0]})
    assert rank_services_by_cpu(metrics, candidates={"a", "b"}) == ["b", "a"]
