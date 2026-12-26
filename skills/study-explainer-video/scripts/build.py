"""Build an explainer video (one self-contained HTML player with a voice) from a script json.

Usage:
    python build.py <folder>/explainer-video/script_en.json            # -> explainer_en.html + explainer_en_transcript.md
    python build.py <json> --open                                      # and open it in the browser
    python build.py <json> --check                                     # only build/check/<json name>/*.png: every figure with its marks
    python build.py <json> --engine silent                             # no voice and no network: for a quick look at the layout
    python build.py <json> --engine kokoro --voice af_heart            # local voice, English only

What it does:
1. reads and checks the script json (format: references/script-format.md);
2. cuts figures, tables and slides out of the pdf into build/img/;
3. makes one mp3 per beat in build/audio/, with sentence times for the subtitles. Everything is cached by its text, so
   after a small change a rebuild takes seconds. Voices:
     edge    (default) the read-aloud voices of Microsoft Edge, through the edge-tts package. ONLINE: every "say" text is
             sent to Microsoft.
     kokoro  Kokoro-82M on this machine (setup_env.py --kokoro). English only.
     silent  silence of about the right length;
4. writes one HTML file with audio, images, fonts and libraries inside, so watching it needs no network, and the
   transcript next to it.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import html as htmllib
import json
import re
import sys
import webbrowser
from pathlib import Path
from urllib.parse import quote

from _common import ASSETS, PORT, SCRIPTS, VIDEO_PREFIX, get_page, need, open_pdf, render, utf8_output, venv_python

VOICES = {"en": "en-US-AndrewMultilingualNeural", "nl": "nl-BE-ArnaudNeural"}  # edge; for another language set "voice"
KOKORO_VOICE = "af_heart"
SAMPLE_RATE = 24000
EDGE_PARALLEL = 2
EDGE_RETRY_AFTER = (2, 6, 15)  # seconds
WORDS_PER_SECOND = 2.5  # 150 words per minute, for the silent engine
COLORS = {"note": {"yellow", "red", "blue", "green"}, "mark": {"yellow", "red", "blue", "green"}, "flow": {"blue", "red", "green", "gray"}}
ELEMENTS = {"title": ["text"], "text": ["text"], "bullet": ["text"], "note": ["text"], "flow": ["boxes"], "figure": [], "mark": ["target"],
            "code": ["text"], "quiz": ["q", "a"], "reveal": ["target"], "dim": [], "undim": []}  # with the fields they cannot do without


def key(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:12]


# ---------- voices: each writes an mp3 and returns the subtitles as [{"t": seconds, "text": sentence}] ----------

def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


async def speak_edge(text: str, voice: str, rate: str, mp3: Path) -> list[dict]:
    import edge_tts
    subs = []
    with open(mp3, "wb") as f:
        async for chunk in edge_tts.Communicate(text, voice, rate=rate, boundary="SentenceBoundary").stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "SentenceBoundary":
                subs.append({"t": round(chunk["offset"] / 1e7, 2), "text": chunk["text"]})
    return subs


_kokoro = {}


def speak_kokoro(text: str, voice: str, rate: str, mp3: Path) -> list[dict]:
    """Sentence by sentence, so the subtitles are exactly on time."""
    import numpy as np
    import soundfile as sf
    accent = voice[0]  # 'a' = American, 'b' = British English
    if accent not in _kokoro:
        from kokoro import KPipeline
        _kokoro[accent] = KPipeline(lang_code=accent, repo_id="hexgrad/Kokoro-82M")
    pause = np.zeros(int(SAMPLE_RATE * 0.18), dtype=np.float32)
    parts, subs, n = [], [], 0
    for sentence in sentences(text):
        subs.append({"t": round(n / SAMPLE_RATE, 2), "text": sentence})
        chunks = [np.asarray(audio) for _, _, audio in _kokoro[accent](sentence, voice=voice, speed=1 + int(rate.rstrip("%")) / 100)]
        for a in (*chunks, pause):
            parts.append(a)
            n += len(a)
    sf.write(mp3, np.concatenate(parts), SAMPLE_RATE, format="MP3")
    return subs


def speak_silent(text: str, mp3: Path) -> list[dict]:
    import numpy as np
    import soundfile as sf
    subs, t = [], 0.0
    for sentence in sentences(text):
        subs.append({"t": round(t, 2), "text": sentence})
        t += len(sentence.split()) / WORDS_PER_SECOND
    sf.write(mp3, np.zeros(int(SAMPLE_RATE * max(t, 0.5)), dtype=np.float32), SAMPLE_RATE, format="MP3")
    return subs


async def make_audio(jobs: list[tuple[str, Path, Path]], engine: str, voice: str, rate: str) -> None:
    """Online a few at a time: the service drops connections when it gets many at once. A dropped one is tried again."""
    free, done = asyncio.Semaphore(EDGE_PARALLEL if engine == "edge" else 1), 0

    async def one(text: str, mp3: Path, meta: Path) -> None:
        nonlocal done
        async with free:
            if engine == "kokoro":
                subs = speak_kokoro(text, voice, rate, mp3)
            elif engine == "silent":
                subs = speak_silent(text, mp3)
            else:
                for wait in (*EDGE_RETRY_AFTER, None):
                    try:
                        subs = await speak_edge(text, voice, rate, mp3)
                        break
                    except Exception:
                        if wait is None:
                            raise
                        await asyncio.sleep(wait)
        meta.write_text(json.dumps(subs, ensure_ascii=False), encoding="utf-8")  # last: marks the mp3 as complete
        done += 1
        print(f"audio {done}/{len(jobs)}", file=sys.stderr)

    failed = [e for e in await asyncio.gather(*(one(*job) for job in jobs), return_exceptions=engine == "edge") if e]
    if failed:
        sys.exit(f"The online voice did not work for {len(failed)} of {len(jobs)} beats ({type(failed[0]).__name__}: {failed[0]}).\n"
                 f"Check the voice name ({voice}) and your connection, and try again: finished audio is kept.\n"
                 f'If it keeps failing, the service may have changed:  "{sys.executable}" "{SCRIPTS / "setup_env.py"}" --upgrade\n'
                 "Or use the local voice (--engine kokoro, English only).")


# ---------- the script json ----------

def problems(script: dict) -> list[str]:
    """What would fail or silently disappear in the player, as one line per problem."""
    out = []
    for si, scene in enumerate(script.get("scenes") or [], 1):
        shown: dict[str, str] = {}
        if not scene.get("beats"):
            out.append(f"scene {si}: no beats")
        for bi, beat in enumerate(scene.get("beats") or [], 1):
            at = f"scene {si}, beat {bi}"
            if beat.get("clear"):
                shown = {}
            for el in beat.get("add", []):
                kind = el.get("type")
                if kind not in ELEMENTS:
                    out.append(f"{at}: unknown element type {kind!r}")
                    continue
                if lacks := [f for f in ELEMENTS[kind] if not el.get(f)]:
                    out.append(f"{at}: {kind} without {' and '.join(lacks)}")
                    continue
                if kind == "figure" and not (el.get("pdf") or script.get("pdf")):
                    out.append(f"{at}: figure without a pdf")
                for color in [el.get("color")] if kind in ("note", "mark") else [b.get("color") for b in el.get("boxes", [])]:
                    if color and color not in COLORS[kind]:
                        out.append(f"{at}: {kind} has color {color!r}; choose from {', '.join(sorted(COLORS[kind]))}")
                if kind == "figure" and any(not isinstance(el.get(k, 1), (int, float)) for k in ("h", "w")):
                    out.append(f"{at}: figure needs h and w as numbers (pixels)")
                if kind == "figure" and "page" not in el:
                    out.append(f"{at}: figure without a page")
                box = el.get("clip") if kind == "figure" else el.get("rect") if kind == "mark" else None
                if kind == "mark" and box is None:
                    out.append(f"{at}: mark without a rect")
                if box is not None and not (len(box) == 4 and 0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
                    out.append(f"{at}: {kind} needs [x0, y0, x1, y1] as fractions between 0 and 1, got {box}")
                targets = [el["target"]] if kind in ("mark", "reveal") else []
                if kind in ("dim", "undim"):
                    targets = el.get("targets") or [el.get("target")]
                for t in targets:
                    if t not in shown:
                        out.append(f"{at}: {kind} points to {t!r}, which is not on screen")
                    elif (kind, shown[t]) not in (("mark", "figure"), ("reveal", "quiz")) and kind in ("mark", "reveal"):
                        out.append(f"{at}: {kind} points to {t!r}, which is a {shown[t]}")
                if el.get("id"):
                    shown[el["id"]] = kind
    return out or ([] if script.get("scenes") else ["no scenes"])


def load(path: Path) -> dict:
    if not path.is_file():
        sys.exit(f"No such script: {path}")
    try:
        script = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        sys.exit(f"{path} is not valid json: {e}")
    if found := problems(script):
        sys.exit(f"{path.name} has {len(found)} problem(s):\n  " + "\n  ".join(found))
    return script


def source_of(el: dict, script: dict, base: Path) -> Path:
    return (base / (el.get("pdf") or script["pdf"])).resolve()


def check_images(script: dict, base: Path, out_dir: Path) -> None:
    """Every figure with its marks as red frames, to check the cut-outs without a browser."""
    from PIL import ImageDraw
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in out_dir.glob("*.png"):
        f.unlink()
    n = 0
    for si, scene in enumerate(script["scenes"], 1):
        figures: list[tuple[str, dict, list]] = []
        for beat in scene["beats"]:
            for el in beat.get("add", []):
                if el["type"] == "figure":
                    figures.append((el.get("id") or f"fig{len(figures) + 1}", el, []))
                elif el["type"] == "mark":
                    next(f for f in reversed(figures) if f[0] == el["target"])[2].append(el["rect"])
        for i, (fid, el, marks) in enumerate(figures, 1):
            src = source_of(el, script, base)
            img = render(get_page(open_pdf(src), el["page"], src), 110, el.get("clip", (0, 0, 1, 1)))
            draw = ImageDraw.Draw(img)
            for x0, y0, x1, y1 in marks:
                draw.rectangle((x0 * img.width, y0 * img.height, x1 * img.width, y1 * img.height), outline=(255, 0, 0), width=2)
            img.save(out_dir / f"s{si:02d}_{i}_{re.sub(r'[^A-Za-z0-9_-]', '_', fid)}.png")
            n += 1
    print(f"{n} figure(s) rendered in {out_dir}")


def transcript(script: dict, total: float) -> str:
    """The video as text: per chapter what is said, which figures are shown, and the pause questions."""
    img, q, a = ("Beeld", "Vraag", "Antwoord") if script.get("lang") == "nl" else ("Visual", "Question", "Answer")
    lines = [f"# {script.get('title', '')}", "", f"{script.get('subtitle', '')} · {total / 60:.0f} min".removeprefix(" · "), ""]
    for i, scene in enumerate(script["scenes"], 1):
        head = " · ".join(x for x in (scene.get("chapter"), scene.get("heading")) if x)
        lines += [f"## {i}. {head or script.get('title', '')}", ""]
        for beat in scene["beats"]:
            for el in beat.get("add", []):
                if el["type"] == "figure" and el.get("caption"):
                    lines += [f"*[{img}: {el['caption']}]*", ""]
                elif el["type"] == "quiz":
                    lines += [f"> **{q}:** {el['q']}", ">", f"> **{a}:** {el['a']}", ""]
            if beat.get("say"):
                lines += [beat["say"], ""]
    return "\n".join(lines)


# ---------- the html ----------

def data_uri(path: Path, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def embed(obj) -> str:
    """Json that is safe inside a <script> element."""
    return json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c")


def vendor(math: bool) -> str:
    """Fonts, rough.js and (for formulas) KaTeX, inlined."""
    v = ASSETS / "vendor"
    latin = "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215"
    latin_ext = "U+0100-0130,U+0132-0151,U+0154-02BA,U+02BD-02C5,U+02C7-02CC,U+1E00-1E9F,U+1EF2-1EFF,U+2113,U+2C60-2C7F,U+A720-A7FF"
    css = ["/* Kalam: (c) Indian Type Foundry; JetBrains Mono: (c) The JetBrains Mono Project Authors. SIL Open Font License 1.1 */"]
    for family, name, weights in (("Kalam", "kalam", (400, 700)), ("JetBrains Mono", "jetbrains-mono", (400, 600))):
        for w in weights:
            for subset, chars in (("latin", latin), ("latin-ext", latin_ext)):
                font = data_uri(v / "fonts" / f"{name}-{subset}-{w}-normal.woff2", "font/woff2")
                css.append(f'@font-face{{font-family:"{family}";font-weight:{w};src:url({font}) format("woff2");unicode-range:{chars}}}')

    def licence(path: Path) -> str:  # MIT asks for the whole notice in every copy
        return f"/*\n{path.read_text(encoding='utf-8').strip()}\n*/\n"

    js = ["/* rough.js */\n" + licence(v / "rough.LICENSE.txt") + (v / "rough.js").read_text(encoding="utf-8")]
    if math:
        k = (v / "katex" / "katex.min.css").read_text(encoding="utf-8")
        k = re.sub(r",url\(fonts/[^)]+\.(?:woff|ttf)\) format\(\"\w+\"\)", "", k)  # woff2 is enough
        css.append("/* KaTeX: (c) Khan Academy and contributors, MIT, see the notice at its script */\n" + re.sub(
            r"url\((fonts/[^)]+\.woff2)\)", lambda m: f"url({data_uri(v / 'katex' / m[1], 'font/woff2')})", k))
        js += ["/* KaTeX and its auto-render extension */\n" + licence(v / "katex" / "LICENSE.txt")
               + (v / "katex" / "katex.min.js").read_text(encoding="utf-8"),
               (v / "katex" / "auto-render.min.js").read_text(encoding="utf-8")]
    return "<style>\n" + "\n".join(css) + "\n</style>\n" + "\n".join(f"<script>{x}</script>" for x in js)


def page(script: dict) -> str:
    parts = {"__TITLE__": htmllib.escape(script.get("title", "Explainer video")), "__VENDOR__": vendor(bool(script.get("math"))),
             "/*__DATA__*/null": embed(script)}
    template = (ASSETS / "player.html").read_text(encoding="utf-8")
    return re.sub("|".join(map(re.escape, parts)), lambda m: parts[m[0]], template)  # in one pass, so no part is searched itself


# ---------- build ----------

def choose_voice(script: dict, engine: str, voice: str | None) -> str:
    voice = voice or script.get("voice")
    lang = script.get("lang", "en")
    if engine == "kokoro":
        if lang != "en":
            sys.exit(f'The local voice only speaks English, and this script has "lang": "{lang}". Use --engine edge (online).')
        return voice if voice and re.fullmatch(r"[ab][fm]_\w+", voice) else KOKORO_VOICE
    if engine == "edge" and not voice and lang not in VOICES:
        sys.exit(f'Set "voice" in the script for "lang": "{lang}". List the voices with:  "{venv_python()}" -m edge_tts --list-voices')
    return voice or VOICES.get(lang, "")


async def build(script_path: Path, engine: str | None = None, voice: str | None = None) -> Path:
    from PIL import Image
    script, base = load(script_path), script_path.parent
    build_dir = base / "build"
    for d in ("audio", "img"):
        (build_dir / d).mkdir(parents=True, exist_ok=True)
    engine = engine or script.get("engine", "edge")
    if engine not in ("edge", "kokoro", "silent"):
        sys.exit(f"Unknown engine: {engine}")
    voice, rate = choose_voice(script, engine, voice), script.get("rate", "+0%")
    script["voice"], script["engine"] = voice, engine
    beats = [b for scene in script["scenes"] for b in scene["beats"]]

    for el in (el for b in beats for el in b.get("add", []) if el["type"] == "figure"):
        src, clip = source_of(el, script, base), el.get("clip", [0, 0, 1, 1])
        if not src.is_file():
            sys.exit(f"No such pdf: {src}")
        png = build_dir / "img" / f"{key(str(src), str(src.stat().st_mtime_ns), str(el['page']), json.dumps(clip))}.png"
        if not png.exists():
            render(get_page(open_pdf(src), el["page"], src), 220, clip).save(png)
        with Image.open(png) as img:
            el["size"] = img.size
        el["src"] = data_uri(png, "image/png")

    audio: list[tuple[dict, Path, Path]] = []
    jobs: dict[Path, tuple[str, Path, Path]] = {}
    for beat in beats:
        text = beat.get("say", "").strip()
        if not text:
            beat["dur"] = beat.get("dur", 2.0)
            continue
        mp3 = build_dir / "audio" / f"{key(engine, voice, rate, text)}.mp3"
        meta = mp3.with_suffix(".json")
        audio.append((beat, mp3, meta))
        if not (mp3.exists() and meta.exists()):
            jobs[mp3] = (text, mp3, meta)
    if jobs:
        need("edge_tts" if engine == "edge" else "kokoro" if engine == "kokoro" else "numpy")
        if engine == "edge":
            print(f"voice: {voice} (online: the spoken text goes to Microsoft)", file=sys.stderr)
        await make_audio(list(jobs.values()), engine, voice, rate)
    import soundfile as sf
    for beat, mp3, meta in audio:
        beat["audio"] = data_uri(mp3, "audio/mpeg")
        beat["subs"] = json.loads(meta.read_text(encoding="utf-8"))
        beat["dur"] = round(sf.info(mp3).duration, 2)

    total = sum(b["dur"] for b in beats)
    out = base / script.get("output", f"{VIDEO_PREFIX}{script.get('lang', 'en')}.html")
    out.write_text(page(script), encoding="utf-8")
    out.with_name(f"{out.stem}_transcript.md").write_text(transcript(script, total), encoding="utf-8")
    print(f"{out}  ({total / 60:.1f} min, {out.stat().st_size / 1e6:.1f} MB)")
    try:  # add it to the library, so it is found outside the folders that are searched too
        from library import register
        register(out)
        print(f"library: http://127.0.0.1:{PORT}/open?path={quote(str(out.resolve()))}")
        print(f'  works while the library runs:  "{sys.executable}" "{SCRIPTS / "library.py"}" --open')
    except Exception as e:  # the video itself is fine without the library
        print(f"(not added to the library: {e})", file=sys.stderr)
    return out


def main() -> None:
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("script", type=Path, help="the script json")
    ap.add_argument("--engine", choices=["edge", "kokoro", "silent"], help="overrides engine from the json")
    ap.add_argument("--voice", help="overrides voice from the json (kokoro: af_heart, am_michael, bf_emma, ...)")
    ap.add_argument("--check", action="store_true", help="only render the figures with their marks")
    ap.add_argument("--open", action="store_true", help="open the video in the browser")
    args = ap.parse_args()
    need("pypdfium2", "PIL", "soundfile")
    path = args.script.resolve()
    if args.check:
        check_images(load(path), path.parent, path.parent / "build" / "check" / path.stem)
        return
    out = asyncio.run(build(path, args.engine, args.voice))
    if args.open:
        webbrowser.open(out.as_uri())


if __name__ == "__main__":
    main()
