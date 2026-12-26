"""Install what the skill needs and report what is there. Uses only the standard library, so any Python 3.10+ can run it.

Usage:
    python setup_env.py              # create ~/.study-explainer-video/venv, install the packages, then report
    python setup_env.py --kokoro     # also install the local voice (large: it brings PyTorch)
    python setup_env.py --upgrade    # newer versions, e.g. when the online voice stops answering
    python setup_env.py --check      # only report

The other scripts find that venv by themselves, so you can keep calling them with any Python.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from _common import HOME, MIN_PYTHON, PACKAGES, SCRIPTS, VENV, utf8_output, venv_python


def modules_in(py: Path, modules=tuple(PACKAGES)) -> set[str]:
    """Which of these modules this Python can import."""
    if not py.exists():
        return set()
    code = f"import importlib.util as u; print(*[m for m in {list(modules)} if u.find_spec(m)])"
    return set(subprocess.run([str(py), "-c", code], capture_output=True, text=True, check=False).stdout.split())


def report() -> bool:
    from screenshots import find_browser
    from to_pdf import find_soffice, has_powerpoint
    required = {m for m in PACKAGES if m != "kokoro"}
    here, venv = modules_in(Path(sys.executable)), modules_in(venv_python())
    # The scripts stay in the Python that called them only when it has everything they need, and otherwise move to the venv.
    # So a package that sits only in the calling Python does not count when the rest is missing there.
    found = (here | venv if required <= here else venv)
    ok = required <= found
    print(f"\nPython {sys.version.split()[0]}  ({sys.executable})\nData folder: {HOME}\n")
    for m in PACKAGES:
        if m in required:
            print(f"  {'ok     ' if m in found else 'MISSING'} {PACKAGES[m]}")
    for name, there, why in (
        ("slides to pdf", find_soffice() or (has_powerpoint() and "PowerPoint"),
         "LibreOffice or, on Windows, PowerPoint; only to read .pptx, a pdf works without it"),
        ("Chrome, Edge or Chromium", find_browser(), "only for screenshots.py, which checks the layout"),
        ("kokoro", "kokoro" in found and "installed", "only for the local voice: setup_env.py --kokoro"),
    ):
        print(f"  {'ok     ' if there else 'absent '} {name}" + (f": {there}" if there else f" ({why})"))
    print("\nReady." if ok else f'\nNot ready. Run:  "{sys.executable}" "{SCRIPTS / "setup_env.py"}"')
    return ok


def install(kokoro: bool, upgrade: bool) -> None:
    if kokoro and sys.version_info >= (3, 13):
        sys.exit("The kokoro package supports Python 3.10 to 3.12. Run this script with one of those "
                 f"(remove {VENV} first if it was made with a newer Python).")
    if "pip" not in modules_in(venv_python(), ["pip"]):  # also when an earlier try stopped halfway
        print(f"Creating {VENV} ...", flush=True)
        if subprocess.run([sys.executable, "-m", "venv", "--clear", str(VENV)], check=False).returncode:
            shutil.rmtree(VENV, ignore_errors=True)
            hint = " On Debian or Ubuntu: sudo apt install python3-venv" if sys.platform == "linux" else ""
            sys.exit(f"Could not create a virtual environment.{hint}")
    cmd = [str(venv_python()), "-m", "pip", "install", "--disable-pip-version-check", "-q"]
    cmd += ["--upgrade"] if upgrade else []
    if kokoro and sys.platform == "linux" and "torch" not in modules_in(venv_python(), ["torch"]):
        # The PyTorch on PyPI brings several GB of CUDA libraries on Linux; the voice is fast enough without a GPU.
        lines = (SCRIPTS / "requirements-kokoro.txt").read_text(encoding="utf-8").splitlines()
        torch = next(line for line in lines if line.startswith("torch"))
        print("Installing PyTorch (CPU version) ...", flush=True)
        if subprocess.run([*cmd, torch, "--index-url", "https://download.pytorch.org/whl/cpu"], check=False).returncode:
            sys.exit("pip failed; see the message above.")
    for name in ["requirements.txt"] + (["requirements-kokoro.txt"] if kokoro else []):
        print(f"Installing {name} ...", flush=True)
        if subprocess.run([*cmd, "-r", str(SCRIPTS / name)], check=False).returncode:
            sys.exit("pip failed; see the message above.")


def main() -> int:
    utf8_output()
    if sys.version_info < MIN_PYTHON:
        sys.exit(f"Python {'.'.join(map(str, MIN_PYTHON))} or newer is needed; this is {sys.version.split()[0]}.")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="only report")
    ap.add_argument("--kokoro", action="store_true", help="also install the local voice")
    ap.add_argument("--upgrade", action="store_true", help="upgrade the packages")
    a = ap.parse_args()
    if not a.check:
        install(a.kokoro, a.upgrade)
    return 0 if report() else 1


if __name__ == "__main__":
    sys.exit(main())
