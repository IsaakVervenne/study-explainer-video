"""Take a screenshot of every chapter of a built video, to check the layout without opening it.

Usage:
    python screenshots.py <script json> <output folder> [chapters, e.g. 3,7-9]

Opens the video in headless Chrome, Edge or Chromium at `video.html#s=<n>` (the last step of chapter n), and also at the
step just before every `clear`, because that picture is gone by the last step. 1600x964, like a normal screen. One browser
at a time with its own temporary profile; what is left of it is stopped after every screenshot, because a headless browser
does not always close by itself on Windows. Exit code 1 if a screenshot is missing.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from _common import VIDEO_PREFIX, need, parse_ranges, utf8_output

CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge",
]


def find_browser() -> str | None:
    return next((p for c in CANDIDATES if (p := c if Path(c).is_file() else shutil.which(c))), None)


def stop_profile(browser: str, profile: Path) -> None:
    """Stop only the processes that run with this temporary profile, never the user's own browser."""
    if sys.platform == "win32":
        ps = (f"Get-CimInstance Win32_Process -Filter \"Name='{Path(browser).name}'\" | "
              f"Where-Object {{ $_.CommandLine -like '*{profile.name}*' }} | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
        subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, check=False)
    else:
        subprocess.run(["pkill", "-f", profile.name], capture_output=True, check=False)
    shutil.rmtree(profile, ignore_errors=True)


def shoot(browser: str, url: str, png: Path, size: str = "1600,964") -> bool:
    profile = Path(tempfile.mkdtemp(prefix="explainer-shot-"))
    cmd = [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--mute-audio", "--no-first-run",
           f"--user-data-dir={profile}", f"--screenshot={png}", f"--window-size={size}", "--virtual-time-budget=6000", url]
    png.unlink(missing_ok=True)
    try:
        subprocess.run(cmd, capture_output=True, timeout=40, check=False)
    except subprocess.TimeoutExpired:
        pass
    stop_profile(browser, profile)
    return png.exists()


def steps(scenes: list[dict], chapters: list[int]) -> list[tuple[str, str]]:
    """(file name part, url fragment) of every picture to take."""
    out = []
    for i in chapters:
        beats = scenes[i - 1]["beats"]
        out += [(f"s{i:02d}_{k:02d}", f"{i}.{k}") for k in range(1, len(beats)) if beats[k].get("clear")]
        out.append((f"s{i:02d}", str(i)))
    return out


def main() -> int:
    need()
    utf8_output()
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    script, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    data = json.loads(script.read_text(encoding="utf-8"))
    html = script.parent / data.get("output", f"{VIDEO_PREFIX}{data.get('lang', 'en')}.html")
    if not html.is_file():
        sys.exit(f"{html} does not exist yet: run build.py first.")
    browser = find_browser()
    if not browser:
        sys.exit("No Chrome, Edge or Chromium found. Install one, or open the video yourself to check the layout.")
    out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for name, fragment in steps(data["scenes"], parse_ranges(sys.argv[3] if len(sys.argv) > 3 else "", len(data["scenes"]))):
        png = out / f"{html.stem}_{name}.png"
        ok = shoot(browser, f"{html.as_uri()}#s={fragment}", png)
        failed += not ok
        print(f"{'ok     ' if ok else 'MISSING'} {png}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
