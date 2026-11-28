"""Pre-compute engine features (data/cache/) for a split. Prints no accuracy.

Usage: python scripts/build_cache.py [dev|holdout]
"""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.engine.features import case_features  # noqa: E402


def _one(case_id: str) -> str:
    case_features(case_id)
    return case_id


if __name__ == "__main__":
    split = sys.argv[1] if len(sys.argv) > 1 else "holdout"
    name = {"dev": "cases_30.json", "holdout": "cases_holdout.json"}[split]
    ids = [c["case_id"] for c in json.loads((ROOT / "eval" / name).read_text(encoding="utf-8"))]
    with ProcessPoolExecutor(max_workers=6) as ex:
        for i, _ in enumerate(ex.map(_one, ids), 1):
            if i % 20 == 0:
                print(f"{i}/{len(ids)}", flush=True)
    print("cached", len(ids))
