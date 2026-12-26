import os
import subprocess
import sys

import _common
import pytest
import screenshots
import to_pdf
from conftest import EXAMPLE, SCRIPTS, run

PDF = EXAMPLE / "source.pdf"


def test_extract_text(tmp_path):
    r = run("extract_text.py", PDF, tmp_path / "out" / "text.txt")
    assert r.returncode == 0, r.stderr
    text = (tmp_path / "out" / "text.txt").read_text(encoding="utf-8")
    assert text.count("===== PAGE ") == 2 and "linear probing" in text


def test_pages_and_crop(tmp_path):
    from PIL import Image
    assert run("pdf_pages.py", PDF, tmp_path, "2").returncode == 0
    assert [p.name for p in tmp_path.glob("*.png")] == ["p02.png"]
    assert run("crop.py", PDF, 1, tmp_path / "table.png", 0.1, 0.578, 0.9, 0.846, "--dpi", 100).returncode == 0
    with Image.open(tmp_path / "table.png") as img:  # A4 at 100 dpi is 827x1169
        assert img.width == pytest.approx(0.8 * 827, abs=2) and img.height == pytest.approx(0.268 * 1169, abs=2)


def test_not_a_pdf(tmp_path):
    fake = tmp_path / "fake.pdf"
    fake.write_text("no pdf", encoding="utf-8")
    r = run("extract_text.py", fake, tmp_path / "x.txt")
    assert r.returncode and "Cannot open" in r.stderr and "Traceback" not in r.stderr


def test_parse_ranges():
    assert _common.parse_ranges("3,7-9,40", 8) == [3, 7, 8]
    assert _common.parse_ranges("", 3) == [1, 2, 3]


def test_missing_package_names_the_command(tmp_path):
    """-S -I: a Python without site-packages stands in for one where nothing is installed."""
    code = f"import sys; sys.path.insert(0, {str(SCRIPTS)!r}); sys.argv = ['x']; from _common import need; need('edge_tts', 'kokoro')"
    r = subprocess.run([sys.executable, "-S", "-c", code], capture_output=True, text=True, check=False,
                       env={**os.environ, "STUDY_EXPLAINER_VIDEO_HOME": str(tmp_path)})
    assert r.returncode == 1 and "Missing Python package(s): edge-tts, kokoro." in r.stderr and 'setup_env.py" --kokoro' in r.stderr


def test_setup_check_is_honest(tmp_path):
    """Nothing is installed in this data folder, so the answer depends only on the calling Python."""
    r = subprocess.run([sys.executable, "-S", str(SCRIPTS / "setup_env.py"), "--check"], capture_output=True, text=True, check=False,
                       env={**os.environ, "STUDY_EXPLAINER_VIDEO_HOME": str(tmp_path)}, encoding="utf-8")
    assert "Data folder: " + str(tmp_path) in r.stdout
    assert ("Not ready" in r.stdout) == bool(r.returncode) == ("MISSING" in r.stdout)


def test_a_failed_setup_leaves_nothing_behind(tmp_path, monkeypatch):
    """Debian without python3-venv: the venv module fails halfway. The next try has to start again."""
    import setup_env
    venv = tmp_path / "venv"
    monkeypatch.setattr(setup_env, "VENV", venv)
    monkeypatch.setattr(setup_env, "venv_python", lambda: venv / "python")

    def fail(cmd, **_):
        venv.mkdir()
        return subprocess.CompletedProcess(cmd, 1)

    monkeypatch.setattr(setup_env.subprocess, "run", fail)
    with pytest.raises(SystemExit, match="Could not create a virtual environment"):
        setup_env.install(kokoro=False, upgrade=False)
    assert not venv.exists()


def test_slides_without_a_converter(tmp_path, monkeypatch, capsys):
    deck = tmp_path / "deck.pptx"
    deck.write_bytes(b"x")
    monkeypatch.setattr(to_pdf, "find_soffice", lambda: None)
    monkeypatch.setattr(to_pdf, "has_powerpoint", lambda: False)
    monkeypatch.setattr(sys, "argv", ["to_pdf.py", str(deck)])
    with pytest.raises(SystemExit, match="needs LibreOffice"):
        to_pdf.main()
    (tmp_path / "deck.pdf").write_bytes(b"already here")
    with pytest.raises(SystemExit, match="already exists"):
        to_pdf.main()


def test_screenshot_steps():
    scenes = [{"beats": [{}, {"clear": True}, {}]}, {"beats": [{}]}]
    assert screenshots.steps(scenes, [1, 2]) == [("s01_01", "1.1"), ("s01", "1"), ("s02", "2")]


@pytest.mark.skipif(not screenshots.find_browser(), reason="needs Chrome, Edge or Chromium")
def test_the_player_draws_a_chapter(lesson, tmp_path):
    from PIL import Image
    r = run("screenshots.py", lesson / "explainer-video" / "script_en.json", tmp_path, "5")
    assert r.returncode == 0, r.stdout + r.stderr
    with Image.open(tmp_path / "explainer_en_s05.png") as img:
        assert len(img.convert("RGB").getcolors(img.width * img.height)) > 500  # a figure with marks, not an empty canvas
