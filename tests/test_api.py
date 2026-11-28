"""API tests. Data-dependent tests are skipped when the RE2 dev case is not available locally."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.app import app, jsonable, opaque_id
from src.engine.features import CACHE, DATA, VERSION

ROOT = Path(__file__).resolve().parent.parent
client = TestClient(app)
DEV_CASE = "re2ob_checkoutservice_delay_2"
HAVE_DATA = (DATA / DEV_CASE).exists() or (CACHE / f"{DEV_CASE}.{VERSION}.pkl").exists()
needs_data = pytest.mark.skipif(not HAVE_DATA, reason="RE2 data not downloaded")


def test_opaque_id_hides_label():
    oid = opaque_id(DEV_CASE)
    assert oid.startswith("ob-") and "checkout" not in oid and "delay" not in oid


def test_jsonable_replaces_nan_and_numpy():
    import numpy as np
    assert jsonable({"a": float("nan"), "b": np.float64(2.0), "c": [np.int64(1)]}) == {"a": None, "b": 2.0, "c": [1]}


def test_cases_lists_all_splits_without_labels():
    r = client.get("/api/cases")
    assert r.status_code == 200
    cases = r.json()
    n = len(json.loads((ROOT / "eval/cases_30.json").read_text())) + len(json.loads((ROOT / "eval/cases_holdout.json").read_text()))
    assert len(cases) == n
    blob = json.dumps(cases)
    assert "re2ob_" not in blob and "ground_truth" not in blob


def test_unknown_case_and_bad_mode():
    assert client.get("/api/investigate/xx-000000").status_code == 404
    assert client.get(f"/api/investigate/{opaque_id(DEV_CASE)}?mode=bogus").status_code == 422


@needs_data
def test_investigate_returns_full_investigation_without_label():
    r = client.get(f"/api/investigate/{opaque_id(DEV_CASE)}?mode=all")
    assert r.status_code == 200
    inv = r.json()
    for key in ("obvious_suspect", "hypotheses", "evidence", "diagnosis", "explanation", "graph", "timeline"):
        assert key in inv
    assert DEV_CASE not in json.dumps(inv)
    ids = {e["id"] for e in inv["evidence"]}
    assert set(inv["diagnosis"]["evidence_chain"]) <= ids
    assert all(set(h["supporting"]) | set(h["refuting"]) <= ids for h in inv["hypotheses"])
    assert 0 < inv["diagnosis"]["confidence"] < 1


@needs_data
def test_naive_and_truth():
    oid = opaque_id(DEV_CASE)
    assert client.get(f"/api/naive/{oid}").json()["prediction"]
    t = client.get(f"/api/truth/{oid}").json()
    assert t["service"] == "checkoutservice" and t["fault"] == "delay"


def test_eval_endpoint_returns_saved_summaries():
    r = client.get("/api/eval")
    assert r.status_code == 200
    if (ROOT / "eval/results/dev.json").exists():
        assert "cases" not in r.json()["dev"] and "summary" in r.json()["dev"]


@needs_data
def test_investigate_adds_simple_view_field_without_changing_existing_ones():
    from src.engine.features import case_features
    from src.engine.investigate import investigate
    r = client.get(f"/api/investigate/{opaque_id(DEV_CASE)}?mode=all").json()
    f = case_features(DEV_CASE)
    plain = investigate(f, f["services"], mode="all")
    assert r["diagnosis"]["root_cause"] == plain["diagnosis"]["root_cause"] and r["ranking"] == plain["ranking"]
    simple = r["simple"]
    assert {s["service"] for s in simple["services"]} == set(r["ranking"])
    assert [s["service"] for s in simple["services"] if s["status"] == "root"] == [r["diagnosis"]["root_cause"]]
    assert simple["start_utc"].endswith("UTC")
    lines = simple["series"]["lines"]
    assert 1 <= len(lines) <= 4 and any(line["role"] == "root" for line in lines)
    assert all(len(line["values"]) == len(simple["series"]["t"]) for line in lines)
    assert "NaN" not in json.dumps(simple)
