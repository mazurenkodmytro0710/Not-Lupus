import json
import re
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo"
DATA_JSON = DEMO / "data" / "cases_demo.json"
DATA_JS = DEMO / "data" / "cases_demo.js"

SERIES = {
    "type": "object",
    "required": ["column", "t", "v", "metric", "service"],
    "properties": {
        "column": {"type": "string"},
        "metric": {"type": "string"},
        "service": {"type": "string"},
        "t": {"type": "array", "items": {"type": "integer"}, "minItems": 2},
        "v": {"type": "array", "items": {"type": ["number", "null"]}, "minItems": 2},
    },
}
IDS = {"type": "array", "items": {"type": "string"}}
VERDICT = {"type": "string", "enum": ["accepted", "rejected"]}

SCHEMA = {
    "type": "object",
    "required": ["note", "bucket_seconds", "cases"],
    "properties": {
        "note": {"type": "string"},
        "bucket_seconds": {"type": "integer"},
        "cases": {
            "type": "array", "minItems": 3, "maxItems": 3,
            "items": {
                "type": "object",
                "required": ["case_name", "why", "source", "opaque_id", "system", "label", "inject_time",
                             "candidates", "obvious_suspect", "hypotheses", "root_service", "fault_type",
                             "confidence", "ranking", "evidence_chain", "rule", "evidence", "series"],
                "properties": {
                    "case_name": {"type": "string", "pattern": "^re2(ob|ss|tt)_"},
                    "source": {"type": "string", "enum": ["eval/results_agent_dev13_v3.json",
                                                          "eval/results_agent_holdout30_v2.json"]},
                    "opaque_id": {"type": "string", "pattern": r"^case_\d{2,}$"},
                    "label": {"type": "object", "required": ["service", "fault"]},
                    "inject_time": {"type": "integer"},
                    "candidates": {"type": "array", "items": {"type": "string"}, "minItems": 2},
                    "obvious_suspect": {
                        "type": "object", "required": ["service", "verdict", "reason", "evidence"],
                        "properties": {"service": {"type": "string"}, "verdict": VERDICT,
                                       "reason": {"type": "string", "minLength": 1}, "evidence": IDS},
                    },
                    "hypotheses": {
                        "type": "array", "minItems": 3, "maxItems": 5,
                        "items": {"type": "object",
                                  "required": ["service", "claim", "verdict", "supporting", "refuting"],
                                  "properties": {"verdict": {"enum": ["kept", "rejected"]},
                                                 "supporting": IDS, "refuting": IDS}},
                    },
                    "root_service": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                    "evidence_chain": {
                        "type": "array", "minItems": 1,
                        "items": {"type": "object", "required": ["evidence_id", "observation"]},
                    },
                    "rule": {"type": "object", "required": ["prediction", "ground_truth_rank"]},
                    "evidence": {"type": "object", "additionalProperties": {"type": "string", "minLength": 1}},
                    "series": {"type": "object", "required": ["suspect_cpu", "true_signal", "true_latency90"],
                               "additionalProperties": SERIES},
                },
            },
        },
    },
}

pytestmark = pytest.mark.skipif(not DATA_JSON.exists(), reason="run python -m src.export_demo first")


@pytest.fixture(scope="module")
def demo():
    return json.loads(DATA_JSON.read_text())


def test_cases_demo_matches_schema(demo):
    jsonschema.validate(demo, SCHEMA)


def test_every_cited_evidence_id_has_a_line(demo):
    for c in demo["cases"]:
        ids = set(c["obvious_suspect"]["evidence"]) | {s["evidence_id"] for s in c["evidence_chain"]}
        for h in c["hypotheses"]:
            ids |= set(h["supporting"]) | set(h["refuting"])
        assert ids <= set(c["evidence"]), (c["case_name"], ids - set(c["evidence"]))
        assert c["root_service"] in c["candidates"] and c["obvious_suspect"]["service"] in c["candidates"]
        for s in c["series"].values():
            assert len(s["t"]) == len(s["v"]) and min(s["t"]) < 0 < max(s["t"])


def test_js_copy_matches_json(demo):
    text = DATA_JS.read_text()
    assert text.startswith("window.DEMO_DATA = ") and text.rstrip().endswith(";")
    assert json.loads(text[len("window.DEMO_DATA = "):].rstrip().rstrip(";")) == demo


def test_index_html_is_offline():
    html = (DEMO / "index.html").read_text()
    assert not re.search(r"https?://", html), "index.html must not contain http(s):// URLs"
    assert "fetch(" not in html
    assert "XMLHttpRequest" not in html and "WebSocket" not in html and "@import" not in html
    srcs = re.findall(r'(?:src|href)\s*=\s*"([^"]+)"', html)
    assert all(not s.startswith("//") for s in srcs), srcs  # no protocol-relative URLs
