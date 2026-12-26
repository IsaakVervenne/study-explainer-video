"""The tests use a data folder of their own and the silent engine, so they need no network and leave your library alone."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "study-explainer-video"
SCRIPTS = SKILL / "scripts"
EXAMPLE = ROOT / "examples" / "hash-tables"

os.environ["STUDY_EXPLAINER_VIDEO_HOME"] = tempfile.mkdtemp(prefix="study-explainer-video-test-")  # before the scripts are imported
sys.path.insert(0, str(SCRIPTS))


def pytest_sessionfinish():
    shutil.rmtree(os.environ["STUDY_EXPLAINER_VIDEO_HOME"], ignore_errors=True)


def run(script: str, *args, **env) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True, encoding="utf-8",
                          env={**os.environ, **env}, check=False, timeout=180)


@pytest.fixture(scope="session")
def lesson(tmp_path_factory) -> Path:
    """The example, built with the silent engine in a folder with a space and an accent in its name."""
    d = tmp_path_factory.mktemp("Course é 1") / "lesson 4"
    (d / "explainer-video").mkdir(parents=True)
    shutil.copy(EXAMPLE / "source.pdf", d)
    shutil.copy(EXAMPLE / "explainer-video" / "script_en.json", d / "explainer-video")
    r = run("build.py", d / "explainer-video" / "script_en.json", "--engine", "silent")
    assert r.returncode == 0, r.stderr
    return d
