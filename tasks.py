"""Cross-platform task runner (Windows has no `make`). The Makefile just forwards here.

  python tasks.py setup        venv (.venv, Python 3.11 via uv when available) + pip deps + npm deps
  python tasks.py data         download RCAEval RE2 (~2.8 GB) into data/
  python tasks.py test         pytest
  python tasks.py eval         eval/run_all.py on dev (fast); `eval-holdout` for the 239 holdout cases
  python tasks.py noise        robustness table on dev
  python tasks.py export       precompute demo investigations into web/public/demo (offline fallback)
  python tasks.py demo         build the UI and serve UI + API on http://127.0.0.1:8000
  python tasks.py dev          API on :8000 and Vite dev server on :5173 (hot reload)
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
VENV = ROOT / ".venv"
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
NPM = "npm.cmd" if os.name == "nt" else "npm"


def run(*cmd: str | Path, cwd: Path = ROOT) -> None:
    print("$", " ".join(map(str, cmd)), flush=True)
    subprocess.run([str(c) for c in cmd], cwd=cwd, check=True)


def py(*args: str) -> None:
    run(PY if PY.exists() else sys.executable, *args)


def _uv() -> list[str] | None:
    """uv on PATH, or uv installed as a module of the current interpreter (`pip install uv`)."""
    exe = shutil.which("uv")
    if exe:
        return [exe]
    probe = subprocess.run([sys.executable, "-m", "uv", "--version"], capture_output=True)
    return [sys.executable, "-m", "uv"] if probe.returncode == 0 else None


def setup() -> None:
    uv = _uv()
    if not PY.exists():
        if uv:
            run(*uv, "venv", "--python", "3.11", VENV)
        else:
            print("uv not found: creating the venv with the current Python "
                  f"{sys.version.split()[0]} (3.11 recommended: `pip install uv` first)", flush=True)
            run(sys.executable, "-m", "venv", VENV)
    if uv:
        run(*uv, "pip", "install", "--python", PY, "-r", "requirements.txt")
    else:
        run(PY, "-m", "pip", "install", "-r", "requirements.txt")
    run(NPM, "ci", cwd=WEB)


def build_ui() -> None:
    run(NPM, "run", "build", cwd=WEB)


def demo() -> None:
    build_ui()
    print("\nNOT LUPUS: open http://127.0.0.1:8000\n", flush=True)
    py("-m", "uvicorn", "src.api.app:app", "--host", "127.0.0.1", "--port", "8000")


def dev() -> None:
    api = subprocess.Popen([str(PY), "-m", "uvicorn", "src.api.app:app", "--host", "127.0.0.1", "--port", "8000"],
                           cwd=ROOT)
    try:
        run(NPM, "run", "dev", cwd=WEB)
    finally:
        api.terminate()


TASKS = {
    "setup": setup,
    "data": lambda: py("scripts/download_re2.py"),
    "test": lambda: py("-m", "pytest", "-q"),
    "eval": lambda: py("eval/run_all.py", "--split", "dev"),
    "eval-holdout": lambda: py("eval/run_all.py", "--split", "holdout"),
    "noise": lambda: py("eval/noise.py", "--split", "dev"),
    "export": lambda: py("scripts/export_demo.py"),
    "build": build_ui,
    "demo": demo,
    "dev": dev,
}

if __name__ == "__main__":
    names = sys.argv[1:] or ["demo"]
    unknown = [n for n in names if n not in TASKS]
    if unknown:
        sys.exit(f"unknown task(s) {unknown}; choose from {list(TASKS)}")
    for n in names:
        TASKS[n]()
