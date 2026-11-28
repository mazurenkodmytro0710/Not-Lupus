"""Not Lupus API (FastAPI).

  uvicorn src.api.app:app --port 8000

Endpoints
  GET /api/health
  GET /api/cases                          opaque case ids (the RE2 directory name contains the label)
  GET /api/investigate/{id}?mode=all|restricted&red_herring=<service>
  GET /api/naive/{id}?mode=...            the naive CPU baseline on the same case
  GET /api/truth/{id}                     ground truth, for the "reveal" step AFTER the diagnosis
  GET /api/eval                           saved summaries from eval/results/*.json (run_all / noise)
The built UI (web/dist) is served at / when it exists.
"""

from __future__ import annotations

import hashlib
import json
import zlib
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from src.candidates import load_root_cause_services
from src.engine.features import CACHE, DATA, VERSION, case_features, compute_features
from src.engine.investigate import investigate
from src.engine.noise import red_herring
from src.engine.traces import load_traces
from src.api.simple import build_simple
from src.loader import load_case

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "eval"
DEMO = EVAL / "demo_cases.json"
RESULT_FILES = ("dev", "holdout", "re3", "dev_ab", "noise_dev", "noise_holdout")
SYSTEM_NAMES = {"ob": "Online Boutique", "ss": "Sock Shop", "tt": "Train Ticket"}

app = FastAPI(title="Not Lupus API", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["GET"], allow_headers=["*"])


def jsonable(x):
    """NaN / inf -> None, numpy scalars -> Python (Starlette refuses NaN in JSON)."""
    if isinstance(x, dict):
        return {str(k): jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, set)):
        return [jsonable(v) for v in x]
    if isinstance(x, np.generic):
        x = x.item()
    if isinstance(x, float) and not np.isfinite(x):
        return None
    return x


def opaque_id(case_id: str) -> str:
    """Stable id that does not reveal the labelled directory name (re2<sys>_<service>_<fault>_<run>)."""
    return f"{case_id[3:5]}-{hashlib.sha1(case_id.encode()).hexdigest()[:6]}"


@lru_cache(maxsize=1)
def _registry() -> dict[str, dict]:
    demo = {d["case_id"]: d for d in (json.loads(DEMO.read_text(encoding="utf-8")) if DEMO.exists() else [])}
    reg = {}
    for split, name in (("dev", "cases_30.json"), ("holdout", "cases_holdout.json")):
        for c in json.loads((EVAL / name).read_text(encoding="utf-8")):
            oid = opaque_id(c["case_id"])
            reg[oid] = {**c, "split": split, "id": oid, "demo": demo.get(c["case_id"])}
    return reg


@lru_cache(maxsize=1)
def _root_causes() -> frozenset[str]:
    return frozenset(load_root_cause_services())


def _case(oid: str) -> dict:
    c = _registry().get(oid)
    if c is None:
        raise HTTPException(404, f"unknown case id {oid!r}")
    return c


def _mode(mode: str) -> str:
    if mode not in ("all", "restricted"):
        raise HTTPException(422, "mode must be 'all' or 'restricted'")
    return mode


def _candidates(f: dict, mode: str) -> list[str]:
    return f["services"] if mode == "all" else [s for s in f["services"] if s in _root_causes()]


def _features(c: dict) -> dict:
    cached = (CACHE / f"{c['case_id']}.{VERSION}.pkl").exists()
    if not cached and not (DATA / c["case_id"]).exists():
        raise HTTPException(503, "RE2 data not available locally; run `make data` "
                                 "(the UI falls back to precomputed investigations)")
    return case_features(c["case_id"])


@lru_cache(maxsize=8)
def _metrics(case_id: str):
    path = DATA / case_id / "metrics.parquet"
    return pd.read_parquet(path) if path.exists() else None


@lru_cache(maxsize=32)
def _herring_features(case_id: str, decoy: str) -> dict:
    rng = np.random.default_rng(zlib.crc32(f"{case_id}:red_herring:{decoy}".encode()))
    case = load_case(DATA / case_id)
    case.pop("ground_truth", None)
    return compute_features(red_herring(case, rng, decoy), load_traces(DATA / case_id))


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "cases": len(_registry()), "data": DATA.exists()}


@app.get("/api/cases")
def cases() -> list[dict]:
    out = [{"id": oid, "system": c["system"], "system_name": SYSTEM_NAMES[c["system"]], "split": c["split"],
            "demo": bool(c["demo"]),
            "title": c["demo"]["title"] if c["demo"] else f"{SYSTEM_NAMES[c['system']]} incident {oid}"}
           for oid, c in _registry().items()]
    order = {oid: (c["demo"] or {}).get("order", 99) for oid, c in _registry().items()}
    return sorted(out, key=lambda x: (not x["demo"], order[x["id"]], x["system"], x["id"]))


@app.get("/api/investigate/{oid}")
def investigate_case(oid: str, mode: str = Query("all"),
                     herring: str | None = Query(None, alias="red_herring")) -> dict:
    c, mode = _case(oid), _mode(mode)
    f = _features(c)
    if herring:
        if herring not in f["services"]:
            raise HTTPException(422, f"unknown service {herring!r}")
        if not (DATA / c["case_id"]).exists():
            raise HTTPException(503, "red herring mode needs the raw RE2 case on disk")
        f = _herring_features(c["case_id"], herring)
    inv = investigate(f, _candidates(f, mode), mode=mode)
    # `simple`: presentation-only extras for the UI's Simple view (added field; nothing existing changed).
    # Red-herring runs keep the Expert view only, so no chart of the unmodified metrics is attached.
    simple = build_simple(f, inv, None if herring else _metrics(c["case_id"]))
    return jsonable({**inv, "case_id": oid, "red_herring": herring, "simple": simple})  # no labelled dir name


@app.get("/api/naive/{oid}")
def naive(oid: str, mode: str = Query("all")) -> dict:
    c, mode = _case(oid), _mode(mode)
    f = _features(c)
    cands = [s for s in _candidates(f, mode) if s in f["cpu"]]
    order = sorted(cands, key=lambda s: (-f["cpu"][s], s))
    return jsonable({"method": "highest mean CPU over the window", "prediction": order[0] if order else None,
                     "ranking": [{"service": s, "mean_cpu": f["cpu"][s]} for s in order[:10]]})


@app.get("/api/truth/{oid}")
def truth(oid: str) -> dict:
    c = _case(oid)
    return {"id": oid, "case_id": c["case_id"], "service": c["ground_truth_service"], "fault": c["fault"],
            "system": c["system"], "split": c["split"], "source": "RCAEval RE2 case label"}


@app.get("/api/eval")
def eval_results() -> dict:
    out = {}
    for name in RESULT_FILES:
        path = EVAL / "results" / f"{name}.json"
        if path.exists():
            d = json.loads(path.read_text(encoding="utf-8"))
            out[name] = d if isinstance(d, list) else {k: v for k, v in d.items() if k not in ("cases", "rows")}
    return out


_DIST = ROOT / "web" / "dist"
if _DIST.exists():
    app.mount("/", StaticFiles(directory=_DIST, html=True), name="ui")
