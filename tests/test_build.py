import asyncio
import copy
import json
import re

import build
import pytest
from conftest import SKILL, run
from library import split_data

SCRIPT = json.loads((SKILL / "references" / "example-script.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def html(lesson):
    return (lesson / "explainer-video" / "explainer_en.html").read_text(encoding="utf-8")


def test_every_beat_has_audio_and_subtitles(html):
    data = split_data(html)[1]
    beats = [b for s in data["scenes"] for b in s["beats"]]
    assert len(beats) == sum(len(s["beats"]) for s in SCRIPT["scenes"])
    assert all(b["audio"].startswith("data:audio/mpeg;base64,") and b["dur"] > 0 and b["subs"] for b in beats)
    figures = [el for b in beats for el in b["add"] if el["type"] == "figure"]
    assert figures and all(f["src"].startswith("data:image/png;base64,") for f in figures)
    width, height = figures[0]["size"]  # Table 1: 80% x 26.8% of an A4 page
    assert width / height == pytest.approx(0.8 * 595 / (0.268 * 842), rel=0.01)


def test_html_loads_nothing_from_elsewhere(html):
    assert not re.findall(r"""(?:src|href)=["']?(?:https?:)?//|url\(["']?(?:https?:)?//|url\(fonts/|@import""", html)
    assert "default-src 'none'" in html
    assert not re.search(r"__[A-Z]+__", html)


def test_licences_travel_with_the_video(html):
    assert html.count("Permission is hereby granted, free of charge") == 2  # rough.js and KaTeX
    assert "Preet Shihn" in html and "Khan Academy" in html


def test_transcript(lesson):
    text = (lesson / "explainer-video" / "explainer_en_transcript.md").read_text(encoding="utf-8")
    assert "## 5. Result · Failed lookups get expensive first" in text
    assert "> **Question:** Why is looking up an absent key" in text


def test_text_cannot_end_the_script_element():
    assert "</script>" not in build.embed({"say": "</script><script>alert(1)</script>"})


def test_check_renders_the_figures(lesson):
    from PIL import Image
    r = run("build.py", lesson / "explainer-video" / "script_en.json", "--check")
    assert r.returncode == 0, r.stderr
    pngs = sorted((lesson / "explainer-video" / "build" / "check" / "script_en").glob("*.png"))
    assert [p.name for p in pngs] == ["s05_1_t1.png", "s06_1_f1.png"]
    with Image.open(pngs[0]) as img:
        assert (255, 0, 0) in {c for _, c in img.convert("RGB").getcolors(img.width * img.height)}


def broken(change) -> list[str]:
    script = copy.deepcopy(SCRIPT)
    change(script["scenes"])
    return build.problems(script)


def element(scenes, kind):
    return next(el for s in scenes for b in s["beats"] for el in b["add"] if el["type"] == kind)


def test_the_example_has_no_problems():
    assert build.problems(SCRIPT) == []
    assert build.problems({}) == ["no scenes"]


@pytest.mark.parametrize(("kind", "change", "message"), [
    ("bullet", {"type": "bulet"}, "unknown element type 'bulet'"),
    ("mark", {"target": "t9"}, "points to 't9', which is not on screen"),
    ("mark", {"rect": [0, 0.9, 1, 1.2]}, "fractions between 0 and 1"),
    ("mark", {"rect": None}, "mark without a rect"),
    ("mark", {"target": None, "targets": ["t1"]}, "mark without target"),
    ("quiz", {"q": None}, "quiz without q"),
    ("note", {"text": ""}, "note without text"),
    ("mark", {"color": "purple"}, "mark has color 'purple'"),
    ("note", {"color": "gray"}, "note has color 'gray'"),
    ("figure", {"clip": [0.5, 0, 0.1, 1]}, "fractions between 0 and 1"),
    ("figure", {"h": "560px"}, "h and w as numbers"),
])
def test_problems_are_named(kind, change, message):
    found = broken(lambda scenes: element(scenes, kind).update(change))
    assert any(message in f and f.startswith("scene ") for f in found), found


def test_a_broken_script_stops_the_build(tmp_path):
    bad = tmp_path / "script_en.json"
    bad.write_text('{"scenes": [{"beats": [{"add": [{"type": "nope"}]}]}]}', encoding="utf-8")
    r = run("build.py", bad, "--engine", "silent")
    assert r.returncode and "scene 1, beat 1: unknown element type 'nope'" in r.stderr
    bad.write_text("{", encoding="utf-8")
    assert "not valid json" in run("build.py", bad).stderr


def test_missing_pdf_and_page(tmp_path, lesson):
    path = tmp_path / "script_en.json"
    path.write_text(json.dumps({**SCRIPT, "pdf": "gone.pdf"}), encoding="utf-8")
    assert "No such pdf" in run("build.py", path, "--engine", "silent").stderr
    figure = {"type": "figure", "page": 99}
    path.write_text(json.dumps({"pdf": str(lesson / "source.pdf"), "scenes": [{"beats": [{"add": [figure]}]}]}), encoding="utf-8")
    assert "has 2 pages, so there is no page 99" in run("build.py", path, "--engine", "silent").stderr


def test_choice_of_voice():
    assert build.choose_voice({"lang": "nl"}, "edge", None).startswith("nl-")
    assert build.choose_voice({"lang": "en", "voice": "en-US-AvaMultilingualNeural"}, "kokoro", None) == build.KOKORO_VOICE
    with pytest.raises(SystemExit, match="only speaks English"):
        build.choose_voice({"lang": "nl"}, "kokoro", None)
    with pytest.raises(SystemExit, match="--list-voices"):
        build.choose_voice({"lang": "fi"}, "edge", None)


def test_the_online_voice_is_tried_again(tmp_path, monkeypatch):
    calls = []

    async def speak(text, voice, rate, mp3):
        calls.append(text)
        if text == "never" or calls.count(text) < 2:
            raise ConnectionError("dropped")
        return [{"t": 0, "text": text}]

    monkeypatch.setattr(build, "speak_edge", speak)
    monkeypatch.setattr(build, "EDGE_RETRY_AFTER", (0, 0))
    jobs = [(t, tmp_path / f"{t}.mp3", tmp_path / f"{t}.json") for t in ("a", "never", "b", "c")]
    with pytest.raises(SystemExit, match="did not work for 1 of 4 beats"):
        asyncio.run(build.make_audio(jobs, "edge", "voice", "+0%"))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.json", "b.json", "c.json"]  # the others are kept
    assert calls.count("never") == 3
