"""Per-case features, computed once and cached under data/cache/ (gitignored).

Features = everything the engine may look at. No ground truth is read here: the case
directory name is never parsed in this module, `load_case(...)["ground_truth"]` is dropped.

- pack:   frozen evidence pack (src/evidence.py) for EVERY service with metrics
          (the restricted candidate mode is a subset: evidence is computed per service)
- cpu:    mean CPU over the whole window per service (input of the naive baseline)
- onsets: src/engine/onset.py
- edges:  src/engine/traces.py edge table (records), [] for Sock Shop
"""

from __future__ import annotations

import pickle
from pathlib import Path

from src.candidates import services_in_metrics
from src.engine.onset import service_onsets
from src.engine.traces import edge_stats, load_traces
from src.evidence import evidence_pack
from src.loader import load_case

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
CACHE = DATA / "cache"
VERSION = "f1"


def compute_features(case: dict, traces=None) -> dict:
    """case: dict with metrics, logs, inject_time, case_id (ground_truth is ignored)."""
    metrics, inject = case["metrics"], case["inject_time"]
    services = sorted(services_in_metrics(metrics))
    cpu = {s: float(metrics[f"{s}_cpu"].mean()) for s in services if f"{s}_cpu" in metrics.columns}
    edges = edge_stats(traces, inject, set(services))
    return {
        "case_id": case["case_id"],
        "inject_time": inject,
        "t_start": int(metrics["time"].min()),
        "t_end": int(metrics["time"].max()),
        "services": services,
        "has_logs": case["logs"] is not None,
        "has_traces": traces is not None,
        "pack": evidence_pack(case, services),
        "cpu": cpu,
        "onsets": service_onsets(metrics, inject, services),
        "edges": edges.to_dict("records"),
    }


def case_features(case_id: str, use_cache: bool = True) -> dict:
    path = CACHE / f"{case_id}.{VERSION}.pkl"
    if use_cache and path.exists():
        return pickle.loads(path.read_bytes())
    case = load_case(DATA / case_id)
    case.pop("ground_truth", None)
    feats = compute_features(case, load_traces(DATA / case_id))
    if use_cache:
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pickle.dumps(feats))
    return feats
