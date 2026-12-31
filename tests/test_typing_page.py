"""The typing page in a real browser. A script in the page presses the keys and leaves what it saw in an attribute."""
import html
import json
import re
import subprocess
import tempfile
from pathlib import Path

import library
import pytest
import screenshots

BROWSER = screenshots.find_browser()
pytestmark = pytest.mark.skipif(not BROWSER, reason="needs Chrome, Edge or Chromium")

BLOCKS = [{"h": "a", "title": "One", "text": "One\nab", "calc": ["1 + 1 = 2"]}, {"h": "b", "title": "Two", "text": "Two"}]
HELPERS = """
const out = {}, sleep = ms => new Promise(r => setTimeout(r, ms));
const press = (key, more = {}) => document.activeElement.dispatchEvent(
  new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...more }));
const write = s => { input.value = s; input.dispatchEvent(new Event("input")); };
const has = c => !!document.querySelector("." + c);
const see = name => { out[name] = { block: bi, typed: typed.length, waits: review, figures: has("withfigs"), below: has("figsbelow") }; };
"""


def play(tmp_path, steps: str, blocks=BLOCKS, **stored) -> dict:
    """Open the page with these settings in localStorage, run the steps and return what see() noted."""
    data = {"id": 1, "title": "Test", "file": "en.txt", "blocks": blocks, "counts": {}, "resume": None, "figs": [], "blockFigs": {},
            "history": []}
    before = "".join(f"localStorage.setItem('evtype:{k}', '{v}');" for k, v in stored.items())
    page = library.TYPER.read_text(encoding="utf-8").replace("/*__DATA__*/null", library.embed(data), 1)
    page = page.replace("<script>", f"<script>{before}</script><script>", 1).replace("</body>", f"""<script>{HELPERS}
      (async () => {{ try {{ {steps} }} catch (e) {{ out.error = String(e); }}
        document.body.dataset.out = JSON.stringify(out); }})();</script></body>""")
    file = tmp_path / "typer.html"
    file.write_text(page, encoding="utf-8")
    profile = Path(tempfile.mkdtemp(prefix="explainer-shot-"))
    cmd = [BROWSER, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}", "--window-size=1600,964",
           "--virtual-time-budget=8000", "--dump-dom", file.as_uri()]
    try:
        dom = subprocess.run(cmd, capture_output=True, timeout=40, check=False).stdout
    except subprocess.TimeoutExpired as e:  # it does not always close by itself on Windows
        dom = e.stdout or b""
    finally:
        screenshots.stop_profile(BROWSER, profile)
    found = re.search(r'data-out="([^"]*)"', dom.decode("utf-8"))
    assert found, "the page did not finish"
    out = json.loads(html.unescape(found[1]))
    assert "error" not in out, out["error"]
    return out


def test_a_finished_block_waits_for_enter(tmp_path):
    """Figures are hidden here, and still appear while the block waits."""
    out = play(tmp_path, """
      start(0); see("typing"); write("One\\nab"); see("done");
      press("Enter"); see("habit"); await sleep(700);
      write("x"); press("Backspace"); see("other keys"); press("Enter"); see("next");
      write("Two"); await sleep(700); press("Enter"); see("result");
    """, figs="0")
    assert out["typing"] == {"block": 0, "typed": 0, "waits": False, "figures": False, "below": False}
    done = {"block": 0, "typed": 6, "waits": True, "figures": True, "below": False}
    assert out["done"] == out["habit"] == out["other keys"] == done  # enter right after the last letter is a habit, not an answer
    assert out["next"] == {"block": 1, "typed": 0, "waits": False, "figures": False, "below": False}
    assert out["result"]["block"] == -1


@pytest.mark.parametrize(("stored", "waits"), [({}, True), ({"wait": "0"}, False), ({"oneblock": "0"}, False), ({"oneblock": "1"}, True)])
def test_the_option_to_wait(tmp_path, stored, waits):
    """oneblock is the option of earlier versions, which stopped after a block."""
    out = play(tmp_path, 'start(0); write("One\\nab"); await sleep(300); see("end");', **stored)
    assert (out["end"]["waits"], out["end"]["block"]) == (waits, 0 if waits else 1)


def test_shortcuts_on_other_keyboards(tmp_path):
    out = play(tmp_path, """
      start(0); see("start");
      press("b", { code: "KeyB", altKey: true }); see("b");
      press("∫", { code: "KeyB", altKey: true }); see("b on macOS");
      press("Dead", { code: "KeyI", altKey: true }); see("i on macOS");
      press("b", { code: "KeyB", altKey: true, ctrlKey: true }); see("AltGr");
      out.mouse = [];
      for (const [key, code] of [["m", "Semicolon"], ["µ", "Semicolon"], ["ь", "KeyM"]]) {
        press(key, { code, altKey: true }); out.mouse.push(has("nomouse")); }
      const top = () => parseFloat(getComputedStyle(main).paddingTop);
      out.tops = [top()];
      for (const more of [{ ctrlKey: true }, { altKey: true }]) { press("ArrowUp", more); out.tops.push(top()); }
      for (let i = 0; i < 40; i++) press("ArrowUp", { ctrlKey: true });
      out.tops.push(top());
    """)
    assert [out[k]["below"] for k in ("start", "b", "b on macOS")] == [False, True, False]
    assert not out["i on macOS"]["figures"] and out["AltGr"] == out["i on macOS"]
    assert out["mouse"] == [True, False, True]  # azerty, azerty on macOS, Cyrillic
    middle, once, twice, edge = out["tops"]
    assert middle > once > twice > edge == 24


def test_a_text_without_figures(tmp_path):
    out = play(tmp_path, """
      start(0); for (const key of "ib") press(key, { altKey: true });
      write("One"); see("done"); out.buttons = !$("#figtoggle").hidden || !$("#figpos").hidden;
    """, blocks=[{"h": "a", "title": "One", "text": "One"}], figpos="below")
    assert out["done"] == {"block": 0, "typed": 3, "waits": True, "figures": False, "below": False} and not out["buttons"]
