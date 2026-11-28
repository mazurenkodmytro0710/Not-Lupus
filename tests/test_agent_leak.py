"""Leak test: nothing the model receives may reveal the case identity or its labels.

Captures every serialized request that diagnose() sends (system prompt, user and tool
messages, tool schemas) for real cases, and asserts:
- no real case folder name (any RCAEval case in data/cases.parquet) appears as a substring;
- no key `case_id`, `ground_truth`, `root_cause` or `source` appears anywhere;
- no key that names a fault type carries case-specific information: the only fault-named
  keys allowed are the constant taxonomy (`fault_types` in the input and the `fault_type`
  enum of the output schema), and their value must be the full list of all fault types.
Keys are checked in everything we send; assistant messages are the model's own earlier
output and are only checked for case names.
"""

import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from src.candidates import case_candidates, load_root_cause_services
from src.house_agent import FAULT_TYPES, build_agent_input, diagnose
from src.loader import load_case

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CASES = ["re2ob_checkoutservice_delay_2", "re2ss_carts_mem_2", "re2tt_ts-auth-service_loss_1"]
FORBIDDEN_KEYS = {"case_id", "ground_truth", "root_cause", "source"}

pytestmark = pytest.mark.skipif(not (DATA / "cases.parquet").exists(), reason="data/ not present")


class CapturingClient:
    """Fake client: records every request; returns a truncation, then a bogus tool call
    (to trigger validator feedback), then the same bogus call again."""

    def __init__(self):
        self.requests = []
        self.script = ["length", "bogus", "bogus"]

    def chat(self, **kwargs):
        self.requests.append(json.loads(json.dumps(kwargs, default=str)))
        step = self.script.pop(0)
        usage = SimpleNamespace(prompt_tokens=1, completion_tokens=1)
        if step == "length":
            msg = SimpleNamespace(content=None, tool_calls=None)
            return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="length")], usage=usage)
        args = json.dumps({"root_service": "nope"})
        call = SimpleNamespace(id="c1", type="function",
                               function=SimpleNamespace(name="submit_diagnosis", arguments=args),
                               model_dump=lambda: {"id": "c1", "type": "function",
                                                   "function": {"name": "submit_diagnosis", "arguments": args}})
        msg = SimpleNamespace(content=None, tool_calls=[call])
        return SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason="tool_calls")], usage=usage)


def _agent_input(case, cands, n):
    # Works for both signatures so this test can also be run against the pre-fix code.
    if "opaque_id" in inspect.signature(build_agent_input).parameters:
        return build_agent_input(case, cands, opaque_id=f"case_{n:02d}")
    return build_agent_input(case, cands)


def _maybe_json(x):
    if isinstance(x, str) and x[:1] in "{[":
        try:
            return json.loads(x)
        except json.JSONDecodeError:
            return x
    return x


def _walk_keys(obj, path=""):
    obj = _maybe_json(obj)
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k, v, f"{path}/{k}"
            yield from _walk_keys(v, f"{path}/{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_keys(v, f"{path}[{i}]")


def _is_full_taxonomy(value) -> bool:
    if isinstance(value, list):
        return sorted(value) == sorted(FAULT_TYPES)
    if isinstance(value, dict) and "enum" in value:
        return sorted(value["enum"]) == sorted(FAULT_TYPES)
    return False


@pytest.fixture(scope="module")
def captured():
    all_case_names = set(pd.read_parquet(DATA / "cases.parquet", columns=["case"])["case"])
    root_causes = load_root_cause_services()
    requests = []
    for n, cid in enumerate(CASES, 1):
        case = load_case(DATA / cid)
        cands = case_candidates(case["metrics"], root_causes)
        client = CapturingClient()
        diagnose(_agent_input(case, cands, n), client, mode="tools")
        requests.extend(client.requests)
    return requests, all_case_names


def test_captured_all_request_kinds(captured):
    requests, _ = captured
    assert len(requests) == 3 * len(CASES)  # initial, after truncation, after validator feedback
    last = requests[2]["messages"]
    assert any(m["role"] == "tool" for m in last) and requests[0]["tools"]


def test_no_case_name_in_any_request(captured):
    requests, names = captured
    blob = json.dumps(requests)
    leaked = sorted(n for n in names if n in blob)
    assert not leaked, f"case names sent to the model: {leaked}"


def test_no_forbidden_or_fault_keys(captured):
    requests, _ = captured
    bad = []
    for r, req in enumerate(requests):
        sent = {"tools": req.get("tools"),
                "messages": [m for m in req["messages"] if m["role"] != "assistant"]}
        for key, value, path in _walk_keys(sent):
            k = key.lower()
            if k in FORBIDDEN_KEYS or "root_cause" in k or "ground_truth" in k:
                bad.append(f"request {r}: forbidden key at {path}")
            elif "fault" in k and not (k in {"fault_types", "fault_type"} and _is_full_taxonomy(value)):
                bad.append(f"request {r}: case-specific fault key at {path} = {value!r}")
    assert not bad, "\n".join(bad[:20])


def test_evidence_items_carry_no_fault_label(captured):
    requests, _ = captured
    user = json.loads(requests[0]["messages"][1]["content"])
    kinds = {it["kind"] for it in user["evidence"]}
    assert kinds <= {"metric", "log", "mean_cpu"}
    for it in user["evidence"]:
        assert not any("fault" in k for k in it), it
