"""Shared by the scripts of this skill: where data lives, a clear message when a dependency is missing, pdf rendering.

Everything the skill keeps outside your own folders sits in one place, ~/.study-explainer-video (or $STUDY_EXPLAINER_VIDEO_HOME):
    profile.md        who the viewer is (written on first use)
    venv/             the Python packages, installed by setup_env.py
    library.sqlite    the video library
    cache/            light copies of the videos for the library (safe to delete)
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

HOME = Path(os.environ.get("STUDY_EXPLAINER_VIDEO_HOME") or Path.home() / ".study-explainer-video")
VENV = HOME / "venv"
SCRIPTS = Path(__file__).resolve().parent
ASSETS = SCRIPTS.parent / "assets"
PORT = int(os.environ.get("STUDY_EXPLAINER_VIDEO_PORT") or 8787)

VIDEO_DIR = "explainer-video"  # folder next to the source
VIDEO_PREFIX = "explainer_"  # explainer_<lang>.html or explainer_<label>_<lang>.html
PROJECT_PROFILE = "explainer-video-profile.md"

MIN_PYTHON = (3, 10)
PACKAGES = {"edge_tts": "edge-tts", "pypdfium2": "pypdfium2", "PIL": "pillow", "soundfile": "soundfile", "numpy": "numpy",
            "kokoro": "kokoro"}


def venv_python() -> Path:
    return VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def missing(*modules: str) -> list[str]:
    return [m for m in modules if importlib.util.find_spec(m) is None]


def need(*modules: str) -> None:
    """Make sure this Python is new enough and has these modules. If not, run the same command again with the Python of
    setup_env.py; if that one lacks them too, stop with the command that installs them."""
    lacking = missing(*modules)
    too_old = sys.version_info < MIN_PYTHON  # for example the python3 that Apple ships
    if not lacking and not too_old:
        return
    py = venv_python()
    if py.exists() and Path(sys.prefix).resolve() != VENV.resolve():
        sys.exit(subprocess.call([str(py), *sys.argv]))
    if too_old:
        sys.exit(f"Python {'.'.join(map(str, MIN_PYTHON))} or newer is needed; this is {sys.version.split()[0]}.\n"
                 f'Run "{SCRIPTS / "setup_env.py"}" once with a newer Python. After that any Python will do.')
    extra = " --kokoro" if "kokoro" in lacking else ""
    sys.exit(f"Missing Python package(s): {', '.join(PACKAGES.get(m, m) for m in lacking)}.\n"
             f'Install them with:  "{sys.executable}" "{SCRIPTS / "setup_env.py"}"{extra}')


def utf8_output() -> None:
    """Windows consoles often default to a code page that cannot print titles with accents or arrows."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def parse_ranges(spec: str, n: int) -> list[int]:
    """"3,7-9" -> [3, 7, 8, 9]; empty means everything. Numbers outside 1..n are dropped."""
    if not spec:
        return list(range(1, n + 1))
    out: list[int] = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out.extend(range(int(a), int(b or a) + 1))
    return [i for i in out if 1 <= i <= n]


# ---------- pdf ----------

def open_pdf(path: Path):
    import pypdfium2
    if not path.is_file():
        sys.exit(f"No such pdf: {path}")
    try:
        return pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError as e:
        sys.exit(f"Cannot open {path}: {e}")


def get_page(doc, number: int, path: Path):
    if not 1 <= number <= len(doc):
        sys.exit(f"{path.name} has {len(doc)} pages, so there is no page {number}.")
    return doc[number - 1]


def render(page, dpi: int, clip=(0, 0, 1, 1)):
    """A page, or the part of it given as fractions [x0, y0, x1, y1] from the top left, as a PIL image."""
    w, h = page.get_size()
    x0, y0, x1, y1 = clip
    cut = (x0 * w, (1 - y1) * h, (1 - x1) * w, y0 * h)  # what to cut off: left, bottom, right, top
    return page.render(scale=dpi / 72, crop=cut).to_pil().convert("RGB")
