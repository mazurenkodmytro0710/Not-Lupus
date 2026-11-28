import copy
import json
from types import SimpleNamespace

import jsonschema

from src.house_agent import diagnose, output_schema, validate_output

AGENT_INPUT = {
    "incident_id": "case_01",
    "candidates": ["alpha", "beta", "gamma"],
    "fault_types": ["cpu", "mem", "disk", "socket", "delay", "loss"],
    "obvious_suspect": "alpha",
    "evidence": [
        {"id": "c.alpha", "service": "alpha", "kind": "mean_cpu", "value": 9.0, "rank": 1},
        {"id": "m.alpha.cpu", "service": "alpha", "kind": "metric", "metric": "cpu", "before": 9.0, "after": 9.1, "rel_change": 0.01},
        {"id": "m.beta.latency-90", "service": "beta", "kind": "metric", "metric": "latency-90", "before": 0.004, "after": 0.2, "rel_change": 49.0},
        {"id": "m.gamma.latency-90", "service": "gamma", "kind": "metric", "metric": "latency-90", "before": 0.1, "after": 0.3, "rel_change": 2.0},
    ],
    "notes": {},
}

VALID = {
    "root_service": "beta",
    "fault_type": "delay",
    "confidence": 0.8,
    "obvious_suspect": {"service": "alpha", "verdict": "rejected",
                        "reason": "CPU already high before the incident and unchanged.",
                        "evidence": ["c.alpha", "m.alpha.cpu"]},
    "hypotheses": [
        {"service": "beta", "claim": "network delay on beta", "supporting": ["m.beta.latency-90"], "refuting": [], "verdict": "kept"},
        {"service": "gamma", "claim": "gamma is the cause", "supporting": ["m.gamma.latency-90"], "refuting": ["m.beta.latency-90"], "verdict": "rejected"},
        {"service": "alpha", "claim": "cpu stress on alpha", "supporting": ["c.alpha"], "refuting": ["m.alpha.cpu"], "verdict": "rejected"},
    ],
    "evidence_chain": [
        {"evidence_id": "m.alpha.cpu", "observation": "alpha CPU flat across the incident"},
        {"evidence_id": "m.beta.latency-90", "observation": "beta p90 latency x50"},
    ],
    "ranking": ["beta", "gamma", "alpha"],
}


def test_valid_output_parses_and_matches_schema():
    raw = json.dumps(VALID)
    jsonschema.validate(json.loads(raw), output_schema(AGENT_INPUT["candidates"]))
    res = validate_output(raw, AGENT_INPUT)
    assert res["ok"], res["errors"]
    assert res["answer"]["root_service"] == "beta"
    assert res["dropped"] == []


def test_schema_violation_is_reported():
    bad = copy.deepcopy(VALID)
    del bad["confidence"]
    res = validate_output(json.dumps(bad), AGENT_INPUT)
    assert not res["ok"] and any("confidence" in e for e in res["errors"])
    assert not validate_output("{not json", AGENT_INPUT)["ok"]


def test_service_absent_from_evidence_pack_is_rejected():
    bad = copy.deepcopy(VALID)
    bad["root_service"] = "frontend"          # not a candidate
    bad["ranking"][0] = "frontend"
    bad["hypotheses"][0]["service"] = "frontend"
    res = validate_output(bad, AGENT_INPUT)
    assert not res["ok"]
    assert any("frontend" in e and "not in the evidence pack" in e for e in res["errors"])
    assert any("frontend" in d for d in res["dropped"])


def test_unknown_evidence_ids_are_dropped():
    ans = copy.deepcopy(VALID)
    ans["hypotheses"][1]["supporting"].append("m.gamma.cpu")          # invented signal
    ans["evidence_chain"].append({"evidence_id": "l.beta.9", "observation": "invented log"})
    res = validate_output(ans, AGENT_INPUT)
    assert res["ok"], res["errors"]
    assert res["answer"]["hypotheses"][1]["supporting"] == ["m.gamma.latency-90"]
    assert all(s["evidence_id"] != "l.beta.9" for s in res["answer"]["evidence_chain"])
    assert any("m.gamma.cpu" in d for d in res["dropped"])


def test_hypothesis_without_valid_evidence_is_dropped():
    ans = copy.deepcopy(VALID)
    ans["hypotheses"][1]["supporting"] = ["m.gamma.cpu"]
    ans["hypotheses"][1]["refuting"] = []
    res = validate_output(ans, AGENT_INPUT)
    assert not res["ok"]  # only 2 hypotheses with evidence remain
    assert any("gamma" in d and "dropped" in d for d in res["dropped"])


def _consistency_errors(ans):
    return [e for e in validate_output(ans, AGENT_INPUT)["errors"] if e.startswith("consistency:")]


def test_consistency_duplicate_hypothesis_service():
    ans = copy.deepcopy(VALID)
    ans["hypotheses"][2]["service"] = "gamma"
    assert any("appears 2 times" in e for e in _consistency_errors(ans))


def test_consistency_rejected_suspect_cannot_be_root():
    ans = copy.deepcopy(VALID)
    ans["root_service"] = "alpha"
    ans["ranking"] = ["alpha", "beta", "gamma"]
    ans["hypotheses"][2]["verdict"] = "kept"
    errs = _consistency_errors(ans)
    assert any("'rejected' but root_service equals it" in e for e in errs)


def test_consistency_accepted_suspect_must_be_root():
    ans = copy.deepcopy(VALID)
    ans["obvious_suspect"]["verdict"] = "accepted"
    errs = _consistency_errors(ans)
    assert any("'accepted' but root_service is 'beta'" in e for e in errs)


class FakeClient:
    """Returns queued responses in order; no network. Each item is a payload dict
    (returned as a tool call) or the string "length" (truncated, no tool call)."""

    def __init__(self, items):
        self.items, self.calls = list(items), []

    def chat(self, **kwargs):
        self.calls.append(copy.deepcopy(kwargs))
        item = self.items.pop(0)
        usage = SimpleNamespace(prompt_tokens=100, completion_tokens=50)
        if item == "length":
            msg = SimpleNamespace(content=None, tool_calls=None)
            return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="length")], usage=usage)
        args = json.dumps(item)
        call = SimpleNamespace(id=f"call{len(self.calls)}", type="function",
                               function=SimpleNamespace(name="submit_diagnosis", arguments=args),
                               model_dump=lambda: {"id": "x", "type": "function",
                                                   "function": {"name": "submit_diagnosis", "arguments": args}})
        msg = SimpleNamespace(content=None, tool_calls=[call])
        return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="tool_calls")], usage=usage)


def test_diagnose_retries_after_invalid_answer():
    bad = copy.deepcopy(VALID)
    bad["root_service"] = "frontend"
    client = FakeClient([bad, VALID])
    out = diagnose(AGENT_INPUT, client, mode="tools")
    assert out["ok"] and out["answer"]["root_service"] == "beta"
    assert len(out["attempts"]) == 2 and out["attempts"][0]["errors"]
    assert (out["usage"]["input_tokens"], out["usage"]["output_tokens"], out["usage"]["requests"]) == (200, 100, 2)
    assert "frontend" in client.calls[1]["messages"][-1]["content"]  # validator feedback sent back


def test_truncation_retried_once_then_fails_and_usage_counted():
    client = FakeClient(["length", "length", VALID])
    out = diagnose(AGENT_INPUT, client, mode="tools")
    assert not out["ok"] and "truncated" in out["failure"]
    assert len(client.calls) == 2                                   # no third call
    assert client.calls[0]["messages"] != client.calls[1]["messages"]  # not an identical resend
    assert client.calls[1]["max_tokens"] == client.calls[0]["max_tokens"] == 8192
    assert [c["finish_reason"] for c in out["usage"]["calls"]] == ["length", "length"]
    assert (out["usage"]["input_tokens"], out["usage"]["output_tokens"]) == (200, 100)


def test_truncation_then_valid_answer():
    out = diagnose(AGENT_INPUT, FakeClient(["length", VALID]), mode="tools")
    assert out["ok"] and out["usage"]["requests"] == 2
