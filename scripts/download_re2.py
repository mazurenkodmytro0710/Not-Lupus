"""Download RCAEval RE2 cases + cases.parquet from HF (phamquiluan/RCAEval) into data/.

Usage: python scripts/download_re2.py [--no-traces]
"""
import sys
from pathlib import Path

from huggingface_hub import snapshot_download

ROOT = Path(__file__).resolve().parent.parent
patterns = ["cases.parquet", "README*", "re2*/metrics.parquet", "re2*/logs.parquet", "re2*/inject_time.txt"]
if "--no-traces" not in sys.argv:
    patterns.append("re2*/traces.parquet")
path = snapshot_download("phamquiluan/RCAEval", repo_type="dataset", local_dir=ROOT / "data",
                         allow_patterns=patterns, max_workers=8)
print("done", path)
