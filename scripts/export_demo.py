"""Export precomputed investigations for the demo cases into web/public/demo/ (offline fallback).

Uses the real API through FastAPI's TestClient, so offline files are byte-for-byte what the live
engine returns. Red-herring variants: top-3 alternative suspects per demo case (mode "all").

Usage: python scripts/export_demo.py [--eval-only | --no-herring]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from src.api.app import app, opaque_id  # noqa: E402

OUT = ROOT / "web" / "public" / "demo"
N_DECOYS = 3


def get(client: TestClient, url: str) -> dict:
    r = client.get(url)
    r.raise_for_status()
    return r.json()


def write(name: str, obj) -> None:
    (OUT / name).write_text(json.dumps(obj, separators=(",", ":")), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    client = TestClient(app)
    demo = json.loads((ROOT / "eval" / "demo_cases.json").read_text(encoding="utf-8"))
    demo_ids = {opaque_id(d["case_id"]) for d in demo}
    write("cases.json", [c for c in get(client, "/api/cases") if c["id"] in demo_ids])
    write("eval.json", get(client, "/api/eval"))
    if "--eval-only" in sys.argv:  # investigations are unchanged while the engine is frozen
        print("refreshed cases.json and eval.json only")
        return
    for d in demo:
        oid = opaque_id(d["case_id"])
        for mode in ("all", "restricted"):
            inv = get(client, f"/api/investigate/{oid}?mode={mode}")
            write(f"{oid}.{mode}.json", inv)
            write(f"{oid}.naive.{mode}.json", get(client, f"/api/naive/{oid}?mode={mode}"))
            if mode == "all" and "--no-herring" not in sys.argv:  # herring files are Expert-only
                for decoy in [s for s in inv["ranking"] if s != inv["diagnosis"]["root_cause"]][:N_DECOYS]:
                    write(f"{oid}.{mode}.herring.{decoy}.json", get(client, f"/api/investigate/{oid}?mode={mode}&red_herring={decoy}"))
        write(f"{oid}.truth.json", get(client, f"/api/truth/{oid}"))
        print("exported", oid, d["title"])
    print("files:", len(list(OUT.glob("*.json"))), "size MB:", round(sum(p.stat().st_size for p in OUT.glob("*.json")) / 1e6, 2))


if __name__ == "__main__":
    main()
