"""Preflight for PERUN: one plain chat call and one tool-calling call.

Prints only status information (never the key). If tool calling does not work,
also probes JSON-schema output mode.

Usage: python -m src.perun_preflight
"""

from __future__ import annotations

import json

from src.house_agent import MODEL, PerunClient


def main() -> None:
    client = PerunClient()
    report = {"model": MODEL}

    r = client.chat(messages=[{"role": "user", "content": "Reply with exactly: OK"}], max_tokens=16, temperature=0)
    report["plain"] = {"content": (r.choices[0].message.content or "")[:40],
                       "finish_reason": r.choices[0].finish_reason,
                       "usage": r.usage.model_dump() if r.usage else None}

    tool = {"type": "function", "function": {
        "name": "add", "description": "Add two integers.",
        "parameters": {"type": "object", "additionalProperties": False, "required": ["a", "b"],
                       "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}}}}}
    r = client.chat(messages=[{"role": "user", "content": "Use the add tool to add 2 and 3."}],
                    tools=[tool], tool_choice={"type": "function", "function": {"name": "add"}},
                    max_tokens=256, temperature=0)
    calls = r.choices[0].message.tool_calls or []
    args = None
    if calls:
        try:
            args = json.loads(calls[0].function.arguments)
        except json.JSONDecodeError:
            args = f"unparseable: {calls[0].function.arguments[:80]}"
    report["tools"] = {"tool_calls": len(calls), "name": calls[0].function.name if calls else None,
                       "arguments": args, "finish_reason": r.choices[0].finish_reason,
                       "works": bool(calls) and args == {"a": 2, "b": 3}}

    if not report["tools"]["works"]:
        schema = {"type": "object", "additionalProperties": False, "required": ["sum"],
                  "properties": {"sum": {"type": "integer"}}}
        r = client.chat(messages=[{"role": "user", "content": "Add 2 and 3. Answer as JSON {\"sum\": <int>}."}],
                        response_format={"type": "json_schema",
                                         "json_schema": {"name": "s", "schema": schema, "strict": True}},
                        max_tokens=64, temperature=0)
        report["json_schema"] = {"content": (r.choices[0].message.content or "")[:80]}

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
