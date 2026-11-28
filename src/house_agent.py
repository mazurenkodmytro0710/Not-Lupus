"""HouseOps agent: differential diagnosis on top of the frozen evidence pack.

Flow for ONE case (the agent never sees the ground truth):
1. build_agent_input(): turns the frozen evidence pack (src/evidence.py) into a
   list of evidence items with stable ids, adds the candidate list and the
   "obvious suspect" (highest mean CPU, src/baseline.py). The case is identified
   only by an opaque id ("case_07"); the real case name encodes the labels and is
   never sent (tests/test_agent_leak.py checks every request).
2. diagnose(): asks the model (PERUN, OpenAI-compatible) for a structured answer,
   via tool calling ("tools") or JSON output ("json_schema" / "json_object").
3. validate_output(): checks the answer against the JSON schema and against the
   evidence pack. Unknown evidence ids are dropped; hypotheses left with no
   evidence, or naming a service that is not a candidate, are dropped. Fatal
   problems (unknown root service, wrong obvious suspect, broken ranking, fewer than
   3 hypotheses left, ...) are sent back to the model, at most MAX_ATTEMPTS times.
   Consistency rules (also fatal): one hypothesis per service; a 'rejected' obvious
   suspect cannot be the root_service; an 'accepted' one must be the root_service.
4. Truncation (finish_reason=length) is logged and retried once with a "be concise"
   note (never an identical resend); a second truncation fails the case.
   Token usage is recorded for every call, including empty / truncated ones.

The system prompt lives in prompts/house_v1.md (PROMPT_VERSION).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import threading
import time
from collections import Counter
from pathlib import Path

import jsonschema

from src.baseline import rank_services_by_cpu
from src.evidence import evidence_pack

ROOT = Path(__file__).resolve().parent.parent
PROMPT_VERSION = "house_v1"
PROMPT_PATH = ROOT / "prompts" / f"{PROMPT_VERSION}.md"

MODEL = "deepseek-v4.1-flash"
FAULT_TYPES = ["cpu", "mem", "disk", "socket", "delay", "loss"]
MAX_ATTEMPTS = 3           # model attempts per case (initial + corrections), truncation retry included
MAX_API_RETRIES = 3        # retries per request on 503 / 429 / connection errors
MAX_OUTPUT_TOKENS = 8192   # per request (the model spends part of it on reasoning tokens)
MAX_LENGTH_RETRIES = 1     # finish_reason=length: one retry with a "be concise" note, then fail
CASE_TOKEN_CAP = 40_000    # input + output tokens per case, all attempts
TRUNCATION_NOTE = ("Your previous response was cut off by the output token limit before the "
                   "diagnosis was submitted. Reason more briefly and submit the complete diagnosis now.")
TOOL_NAME = "submit_diagnosis"
TEMPLATE_CHARS = 160


def load_prompt() -> tuple[str, str]:
    text = PROMPT_PATH.read_text()
    return text, hashlib.sha256(text.encode()).hexdigest()


# --------------------------------------------------------------------------- input

def _r(x: float) -> float:
    return float(f"{x:.4g}")


OPAQUE_ID = re.compile(r"^case_\d{2,}$")


def build_agent_input(case: dict, candidates: list[str], opaque_id: str) -> dict:
    """Agent-facing view of the frozen evidence pack.

    The real case name (which encodes the root-cause service and fault type) is NOT
    included: the case is identified only by `opaque_id` (e.g. "case_07"). The mapping
    opaque id -> real case lives in the eval code / a separate file, never in a request.
    """
    if not OPAQUE_ID.match(opaque_id):
        raise ValueError(f"opaque_id must look like 'case_07', got {opaque_id!r}")
    pack = evidence_pack(case, candidates)
    metrics = case["metrics"]
    cpu_rank = rank_services_by_cpu(metrics, candidates=set(candidates))
    items, notes = [], {}
    for rank, s in enumerate(cpu_rank, 1):
        items.append({"id": f"c.{s}", "service": s, "kind": "mean_cpu",
                      "value": _r(metrics[f"{s}_cpu"].mean()), "rank": rank})
    for s in candidates:
        ev = pack[s]
        for m, d in ev["metrics"].items():
            items.append({"id": f"m.{s}.{m}", "service": s, "kind": "metric", "metric": m,
                          "before": _r(d["before"]), "after": _r(d["after"]),
                          "rel_change": _r(d["rel_change"])})
        logs = ev["logs"]
        if logs:
            for k, t in enumerate(logs["top_templates"], 1):
                items.append({"id": f"l.{s}.{k}", "service": s, "kind": "log",
                              "template": t["template"][:TEMPLATE_CHARS],
                              "before": t["before"], "after": t["after"]})
        notes[s] = {"missing_metrics": ev["missing_metrics"], "has_logs": bool(logs)}
    return {
        "incident_id": opaque_id,
        "candidates": list(candidates),
        "fault_types": FAULT_TYPES,
        "obvious_suspect": cpu_rank[0] if cpu_rank else None,
        "evidence": items,
        "notes": notes,
    }


# -------------------------------------------------------------------------- schema

def output_schema(candidates: list[str] | None = None) -> dict:
    """JSON schema of the final answer. With `candidates`, services are enum-restricted
    (model-facing); without, services are plain strings (checked semantically)."""
    svc = {"type": "string", "enum": list(candidates)} if candidates else {"type": "string"}
    ids = {"type": "array", "items": {"type": "string"}}
    ranking = {"type": "array", "items": svc}
    if candidates:
        ranking |= {"minItems": len(candidates), "maxItems": len(candidates)}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["root_service", "fault_type", "confidence", "obvious_suspect",
                     "hypotheses", "evidence_chain", "ranking"],
        "properties": {
            "root_service": svc,
            "fault_type": {"type": "string", "enum": FAULT_TYPES},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "obvious_suspect": {
                "type": "object", "additionalProperties": False,
                "required": ["service", "verdict", "reason", "evidence"],
                "properties": {"service": svc,
                               "verdict": {"type": "string", "enum": ["accepted", "rejected"]},
                               "reason": {"type": "string"}, "evidence": ids},
            },
            "hypotheses": {
                "type": "array", "minItems": 3, "maxItems": 5,
                "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["service", "claim", "supporting", "refuting", "verdict"],
                    "properties": {"service": svc, "claim": {"type": "string"},
                                   "supporting": ids, "refuting": ids,
                                   "verdict": {"type": "string", "enum": ["kept", "rejected"]}},
                },
            },
            "evidence_chain": {
                "type": "array", "minItems": 1,
                "items": {"type": "object", "additionalProperties": False,
                          "required": ["evidence_id", "observation"],
                          "properties": {"evidence_id": {"type": "string"},
                                         "observation": {"type": "string"}}},
            },
            "ranking": ranking,
        },
    }


# ---------------------------------------------------------------------- validation

class ValidationResult(dict):
    """{"ok": bool, "answer": cleaned answer or None, "errors": [...], "dropped": [...]}"""


def validate_output(raw: str | dict, agent_input: dict) -> ValidationResult:
    errors, dropped = [], []
    try:
        obj = json.loads(raw) if isinstance(raw, str) else copy.deepcopy(raw)
    except json.JSONDecodeError as e:
        return ValidationResult(ok=False, answer=None, errors=[f"invalid JSON: {e}"], dropped=[])

    structural = jsonschema.Draft202012Validator(output_schema())
    schema_errors = [f"schema: {'/'.join(map(str, e.path)) or '<root>'}: {e.message}"
                     for e in structural.iter_errors(obj)]
    if schema_errors:
        return ValidationResult(ok=False, answer=None, errors=schema_errors, dropped=[])

    cands = set(agent_input["candidates"])
    known = {it["id"] for it in agent_input["evidence"]}

    def keep_known(id_list: list[str], where: str) -> list[str]:
        out = []
        for i in id_list:
            if i in known:
                out.append(i)
            else:
                dropped.append(f"{where}: unknown evidence id {i!r}")
        return out

    if obj["root_service"] not in cands:
        errors.append(f"root_service {obj['root_service']!r} is not in the evidence pack candidates")

    os_ = obj["obvious_suspect"]
    if os_["service"] != agent_input["obvious_suspect"]:
        errors.append(f"obvious_suspect.service must be {agent_input['obvious_suspect']!r}, got {os_['service']!r}")
    os_["evidence"] = keep_known(os_["evidence"], "obvious_suspect")
    if not os_["evidence"]:
        errors.append("obvious_suspect verdict cites no valid evidence id")

    # Consistency rules (errors prefixed "consistency:" so they can be counted).
    for svc, k in Counter(h["service"] for h in obj["hypotheses"]).items():
        if k > 1:
            errors.append(f"consistency: service {svc!r} appears {k} times in hypotheses; use one hypothesis per service")
    if os_["verdict"] == "rejected" and obj["root_service"] == os_["service"]:
        errors.append(f"consistency: obvious_suspect {os_['service']!r} is 'rejected' but root_service equals it")
    if os_["verdict"] == "accepted" and obj["root_service"] != os_["service"]:
        errors.append(f"consistency: obvious_suspect {os_['service']!r} is 'accepted' but root_service is {obj['root_service']!r}")

    kept_hyps = []
    for n, h in enumerate(obj["hypotheses"], 1):
        if h["service"] not in cands:
            dropped.append(f"hypothesis {n}: service {h['service']!r} is not in the evidence pack")
            continue
        h["supporting"] = keep_known(h["supporting"], f"hypothesis {n}")
        h["refuting"] = keep_known(h["refuting"], f"hypothesis {n}")
        if not h["supporting"] and not h["refuting"]:
            dropped.append(f"hypothesis {n} ({h['service']}): no valid evidence, dropped")
            continue
        kept_hyps.append(h)
    obj["hypotheses"] = kept_hyps
    if len(kept_hyps) < 3:
        errors.append(f"only {len(kept_hyps)} hypotheses with valid evidence remain; need 3-5")
    if not any(h["service"] == obj["root_service"] and h["verdict"] == "kept" and h["supporting"]
               for h in kept_hyps):
        errors.append("root_service must be a 'kept' hypothesis with supporting evidence")

    chain = []
    for n, step in enumerate(obj["evidence_chain"], 1):
        if step["evidence_id"] in known:
            chain.append(step)
        else:
            dropped.append(f"evidence_chain step {n}: unknown evidence id {step['evidence_id']!r}")
    obj["evidence_chain"] = chain
    if not chain:
        errors.append("evidence_chain has no valid evidence id")

    if sorted(obj["ranking"]) != sorted(cands):
        errors.append("ranking must list every candidate exactly once")
    elif obj["ranking"][0] != obj["root_service"]:
        errors.append("ranking[0] must equal root_service")

    return ValidationResult(ok=not errors, answer=obj if not errors else None,
                            errors=errors, dropped=dropped)


# -------------------------------------------------------------------------- client

class ApiUnavailable(RuntimeError):
    """Raised when the API keeps failing; the caller must stop, not retry further."""


class PerunClient:
    """OpenAI-compatible PERUN client: <=4 parallel requests, <=60 requests/min,
    503 "waking up" / 429 handled with Retry-After, at most MAX_API_RETRIES retries.
    Every response that arrives is returned (also empty or truncated ones), so the
    caller can record its token usage; content problems are handled by diagnose()."""

    def __init__(self, max_parallel: int = 4, per_minute: int = 60):
        from dotenv import load_dotenv
        from openai import OpenAI

        load_dotenv(ROOT / ".env")
        base_url, api_key = os.getenv("PERUN_BASE_URL"), os.getenv("PERUN_API_KEY")
        if not base_url:
            raise RuntimeError("PERUN_BASE_URL is not set")
        if not api_key:
            raise RuntimeError("PERUN_API_KEY is not set")
        self._client = OpenAI(base_url=base_url, api_key=api_key, max_retries=0, timeout=180)
        self._sem = threading.Semaphore(max_parallel)
        self._interval = 60.0 / per_minute
        self._lock = threading.Lock()
        self._next_start = 0.0

    def _throttle(self) -> None:
        with self._lock:
            now = time.monotonic()
            wait = self._next_start - now
            self._next_start = max(now, self._next_start) + self._interval
        if wait > 0:
            time.sleep(wait)

    def chat(self, **kwargs):
        from openai import APIConnectionError, APIStatusError, APITimeoutError

        last = None
        for attempt in range(MAX_API_RETRIES + 1):
            with self._sem:
                self._throttle()
                try:
                    resp = self._client.chat.completions.create(model=MODEL, **kwargs)
                except APIStatusError as e:
                    if e.status_code not in (429, 503):
                        raise
                    retry_after = e.response.headers.get("retry-after", "5")
                    last = f"HTTP {e.status_code} ({str(e)[:120]})"
                    delay = min(float(retry_after) if retry_after.replace(".", "", 1).isdigit() else 5.0, 120.0)
                except (APIConnectionError, APITimeoutError) as e:
                    last, delay = f"{type(e).__name__}", 5.0
                else:
                    return resp
            if attempt < MAX_API_RETRIES:
                time.sleep(delay)
        raise ApiUnavailable(f"API failed after {MAX_API_RETRIES} retries: {last}")


# --------------------------------------------------------------------------- agent

def _request_kwargs(mode: str, candidates: list[str]) -> dict:
    schema = output_schema(candidates)
    if mode == "tools":
        return {"tools": [{"type": "function", "function": {
                    "name": TOOL_NAME, "description": "Submit the final diagnosis.",
                    "parameters": schema}}],
                "tool_choice": {"type": "function", "function": {"name": TOOL_NAME}}}
    if mode == "json_schema":
        return {"response_format": {"type": "json_schema", "json_schema": {
                    "name": "diagnosis", "schema": schema, "strict": True}}}
    if mode == "json_object":
        return {"response_format": {"type": "json_object"}}
    raise ValueError(f"unknown mode {mode!r}")


def _extract(resp, mode: str) -> tuple[str | None, object]:
    """Return (raw JSON text or None, assistant message or None) from a response."""
    msg = resp.choices[0].message if resp.choices else None
    if msg is None:
        return None, None
    if mode == "tools":
        calls = [c for c in (msg.tool_calls or []) if c.function.name == TOOL_NAME]
        return (calls[0].function.arguments if calls else None), msg
    return msg.content, msg


def diagnose(agent_input: dict, client: PerunClient, mode: str = "tools",
             token_cap: int = CASE_TOKEN_CAP) -> dict:
    """Run the agent on one case. Usage is recorded for EVERY call, including
    empty, truncated and rejected responses (usage["calls"])."""
    system, prompt_sha = load_prompt()
    if mode == "json_object":
        system += "\n\n## Output schema\n\n" + json.dumps(output_schema(agent_input["candidates"]))
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": json.dumps(agent_input, separators=(",", ":"))}]
    kwargs = _request_kwargs(mode, agent_input["candidates"])
    usage = {"input_tokens": 0, "output_tokens": 0, "requests": 0, "calls": []}
    attempts, length_retries, failure = [], 0, None
    meta = {"mode": mode, "prompt_version": PROMPT_VERSION, "prompt_sha256": prompt_sha}

    for attempt in range(1, MAX_ATTEMPTS + 1):
        if usage["input_tokens"] + usage["output_tokens"] >= token_cap:
            failure = "token cap reached"
            break
        resp = client.chat(messages=messages, max_tokens=MAX_OUTPUT_TOKENS, temperature=0, **kwargs)
        u_in = (resp.usage.prompt_tokens or 0) if resp.usage else 0
        u_out = (resp.usage.completion_tokens or 0) if resp.usage else 0
        finish = resp.choices[0].finish_reason if resp.choices else None
        usage["requests"] += 1
        usage["input_tokens"] += u_in
        usage["output_tokens"] += u_out
        usage["calls"].append({"attempt": attempt, "finish_reason": finish,
                               "input_tokens": u_in, "output_tokens": u_out, "usage_reported": bool(resp.usage)})

        if finish == "length":
            attempts.append({"attempt": attempt, "finish_reason": finish,
                             "errors": ["truncated: finish_reason=length"], "dropped": []})
            if length_retries >= MAX_LENGTH_RETRIES:
                failure = "truncated again after the length retry (finish_reason=length)"
                break
            length_retries += 1
            messages.append({"role": "user", "content": TRUNCATION_NOTE})  # not an identical resend
            continue

        raw, msg = _extract(resp, mode)
        if raw is None:
            check = ValidationResult(ok=False, answer=None, errors=["no structured output returned"], dropped=[])
        else:
            check = validate_output(raw, agent_input)
        attempts.append({"attempt": attempt, "finish_reason": finish,
                         "errors": check["errors"], "dropped": check["dropped"]})
        if check["ok"]:
            return {"ok": True, "answer": check["answer"], "attempts": attempts, "usage": usage,
                    "failure": None, **meta}

        feedback = ("Your answer was rejected by the validator:\n- " + "\n- ".join(check["errors"])
                    + "\nFix these problems and submit the full answer again.")
        if mode == "tools" and msg is not None and msg.tool_calls:
            messages.append({"role": "assistant", "content": msg.content or "",
                             "tool_calls": [c.model_dump() for c in msg.tool_calls]})
            for c in msg.tool_calls:
                messages.append({"role": "tool", "tool_call_id": c.id, "content": feedback})
        else:
            if msg is not None and msg.content:
                messages.append({"role": "assistant", "content": msg.content})
            messages.append({"role": "user", "content": feedback})
    else:
        failure = f"no valid answer after {MAX_ATTEMPTS} attempts"

    return {"ok": False, "answer": None, "attempts": attempts, "usage": usage, "failure": failure, **meta}
