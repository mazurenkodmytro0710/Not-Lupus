"""Fault type from the metric signature of the chosen root service.

v2 rule (fitted on dev-30 only; v1 "largest relative change wins" scored 53 % on dev because
stress-ng memory / socket stressors also burn CPU). Priority tree on rel_change values:

1. diskio rises by >= DISK_MIN (disk stress multiplies I/O by 10^4..10^7)         -> disk
2. cpu rises by >= STRESS_CPU (every stress-ng stressor burns CPU):
     mem    >= MEM_MIN                                                             -> mem
     socket >= SOCKET_MIN                                                          -> socket
     otherwise                                                                     -> cpu
3. no resource stress -> network fault:
     socket >= LOSS_SOCKET or mem >= LOSS_MEM (retransmissions keep buffers busy)
     or error >= LOSS_ERROR, or an error-like log template grew                    -> loss
     otherwise                                                                     -> delay
Returns (fault_type, reason, evidence_ids). Never uses ground truth.
"""

from __future__ import annotations

import re

DISK_MIN = 1_000.0
STRESS_CPU = 1.0
MEM_MIN = 1.5
SOCKET_MIN = 0.75
LOSS_SOCKET = 1.0
LOSS_MEM = 1.0
LOSS_ERROR = 0.05
_ERROR_WORDS = re.compile(r"error|exception|fail|timeout|refused|reset|unavailable", re.I)


def _rel(metrics: dict, m: str) -> float:
    return metrics.get(m, {}).get("rel_change", 0.0)


def infer_fault_type(service: str, evidence: dict) -> tuple[str, str, list[str]]:
    metrics = evidence.get("metrics", {})
    cpu, mem, sock = _rel(metrics, "cpu"), _rel(metrics, "mem"), _rel(metrics, "socket")
    disk, err = _rel(metrics, "diskio"), _rel(metrics, "error")

    def ids(*ms: str) -> list[str]:
        return [f"m.{service}.{m}" for m in ms if m in metrics]

    if disk >= DISK_MIN:
        return "disk", f"disk I/O of {service} exploded ({disk:+.3g}x relative change)", ids("diskio")
    if cpu >= STRESS_CPU:
        if mem >= MEM_MIN:
            return "mem", f"memory of {service} rose {mem:+.0%} together with CPU ({cpu:+.0%})", ids("mem", "cpu")
        if sock >= SOCKET_MIN:
            return "socket", f"open sockets of {service} rose {sock:+.0%} together with CPU ({cpu:+.0%})", ids("socket", "cpu")
        return "cpu", f"CPU of {service} rose {cpu:+.0%} while memory and sockets stayed close to baseline", ids("cpu")
    if sock >= LOSS_SOCKET or mem >= LOSS_MEM:
        return "loss", (f"latency of {service} rose without CPU stress, with socket {sock:+.0%} / memory "
                        f"{mem:+.0%} growth typical of retransmissions"), ids("latency-90", "socket", "mem")
    if err >= LOSS_ERROR:
        return "loss", f"error rate of {service} rose ({err:+.0%}) without CPU stress", ids("error", "latency-90")
    for k, t in enumerate((evidence.get("logs") or {}).get("top_templates", []), 1):
        if t["delta"] > 0 and _ERROR_WORDS.search(t["template"]):
            return "loss", f"error-like log template of {service} grew ({t['before']}->{t['after']})", [f"l.{service}.{k}"]
    return ("delay", f"latency of {service} rose without resource stress, errors or retransmission signs",
            ids("latency-90", "latency-50")[:1])
