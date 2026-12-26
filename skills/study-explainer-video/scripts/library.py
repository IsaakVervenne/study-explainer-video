"""Library: all your explainer videos on one local page, with search, progress and a transcript.

Usage:
    python library.py --root <folder> --open      # first time: a folder to search (remembered; may be given more than once)
    python library.py --open                      # after that: start it and open the browser
    python library.py --autostart on              # Windows: start hidden at logon (off = stop doing that)
    python library.py --list-roots / --remove-root <folder>

What it does:
1. looks for explainer-video/explainer_*.html in the given folders, plus every video that build.py registered (so videos
   outside those folders show up too);
2. reads the DATA inside each video (title, chapters, duration, pause questions, first marked figure as thumbnail) and
   keeps it in ~/.study-explainer-video/library.sqlite; only changed files are read again;
3. takes as topic the folder with the nearest explainer-video-profile.md, for example a course or a project; a "topic" in
   the script json goes first;
4. serves http://127.0.0.1:8787: an overview with filters per topic and folder, search in titles and in what is said
   (SQLite FTS5), and a watch page with chapters, transcript and more of the same topic.

It only listens on this machine. Videos and library share one origin, so the progress that the player keeps in
localStorage shows up here as a bar and as "Continue watching". Standard library only; Pillow, which the skill needs
anyway, makes the thumbnails smaller if it is there.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
from email.utils import formatdate, parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from _common import ASSETS, HOME, PORT, PROJECT_PROFILE, VIDEO_DIR, VIDEO_PREFIX, need, utf8_output

DB = HOME / "library.sqlite"
# Light versions of the videos: pages/<key>.html without base64, assets/<sha1>.<ext> named after their content.
CACHE = HOME / "cache"
ASSET_EXT = {"audio/mpeg": "mp3", "image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp",
             "image/svg+xml": "svg"}
ASSET_TYPE = {v: k for k, v in ASSET_EXT.items()}
ASSET_NAME = re.compile(r"^[0-9a-f]{40}\.(" + "|".join(ASSET_TYPE) + r")$")
SKIP = {".git", "node_modules", "build", "__pycache__", ".venv", "venv", "AppData"}
RESCAN_AFTER = 15  # seconds; a page view after that scans again (fast: only a stat, unless something changed)

SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
  id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, mtime REAL, size INTEGER,
  title TEXT, subtitle TEXT, lang TEXT, topic TEXT, folder TEXT,
  duration REAL, chapters INTEGER, quizzes INTEGER, starts TEXT, scenes TEXT, thumb BLOB, thumb_type TEXT,
  watched REAL, assets TEXT);
CREATE TABLE IF NOT EXISTS registered (path TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS typing_log (
  id INTEGER PRIMARY KEY, text TEXT NOT NULL, block TEXT NOT NULL, session TEXT, at REAL,
  secs REAL, chars INTEGER, keys INTEGER, errors INTEGER, wrong INTEGER);
CREATE INDEX IF NOT EXISTS typing_log_text ON typing_log (text, block);
CREATE TABLE IF NOT EXISTS typing_pos (text TEXT PRIMARY KEY, block TEXT, at REAL);
CREATE TABLE IF NOT EXISTS watch_log (path TEXT NOT NULL, day TEXT NOT NULL, secs REAL, first REAL, last REAL,
  PRIMARY KEY (path, day));
CREATE VIRTUAL TABLE IF NOT EXISTS search USING fts5(
  heading, body, video UNINDEXED, scene UNINDEXED, tokenize = 'unicode61 remove_diacritics 2');
"""


# ---------- database ----------

def connect() -> sqlite3.Connection:
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB, timeout=10)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    return con


def canon(path: str | Path) -> str:
    """One spelling per file. Windows ignores case, so "Documents" and "documents" are the same path; realpath gives the
    spelling on disk (otherwise a video would be listed twice)."""
    return os.path.realpath(path)


def local_path(path: str, windows: bool = sys.platform == "win32") -> bool:
    """Whether /open may look up this path on disk. A network path would make Windows log in to that server, and there are several ways
    to write one (\\\\server, \\\\?\\UNC, \\??\\UNC), so there only a drive letter will do."""
    if windows:
        return bool(re.match(r"[A-Za-z]:[\\/]", path))
    return path.startswith("/") and not path.startswith("//")


def register(path: str | Path) -> None:
    """Called by build.py after every build, so the library also finds videos outside the roots."""
    con = connect()
    with con:
        con.execute("INSERT OR IGNORE INTO registered VALUES (?)", (canon(path),))
    con.close()


def find_video(con, path: str) -> int | None:
    """The number of a video that the library already has, for a path from outside. The spelling that build.py prints is
    compared as it is, so that also works for a video on a network drive; another spelling is looked up on disk first."""
    def number(p: str) -> int | None:
        r = con.execute("SELECT id FROM videos WHERE path = ?", (p,)).fetchone()
        return r[0] if r else None
    return number(path) or (number(canon(path)) if local_path(path) else None)


def get_roots(con) -> list[str]:
    row = con.execute("SELECT value FROM settings WHERE key = 'roots'").fetchone()
    return json.loads(row[0]) if row else []


def set_roots(con, roots: list[str]) -> None:
    with con:
        con.execute("INSERT OR REPLACE INTO settings VALUES ('roots', ?)", (json.dumps(sorted(set(roots))),))


# ---------- indexing ----------

def is_video(name: str) -> bool:
    return name.startswith(VIDEO_PREFIX) and name.endswith(".html")


def candidates(con) -> set[str]:
    found: set[str] = set()
    for root in get_roots(con):
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP and not x.startswith(".")]
            if os.path.basename(d) == VIDEO_DIR:
                found |= {os.path.join(d, f) for f in files if is_video(f)}
    for (p,) in con.execute("SELECT path FROM registered").fetchall():
        d = os.path.dirname(p)
        if os.path.isfile(p):
            found.add(p)
        if os.path.isdir(d):
            found |= {os.path.join(d, f) for f in os.listdir(d) if is_video(f)}
    return {canon(p) for p in found}


DATA_LINE = "\nconst DATA = "


def split_data(html: str) -> tuple[str, dict, str]:
    """build.py puts the script json (with durations, audio and images) on one line: const DATA = {...};
    Returns (everything before it, DATA, everything after it)."""
    i = html.find(DATA_LINE)
    if i < 0:
        raise ValueError("no DATA found (not an explainer video?)")
    i += len(DATA_LINE)
    j = html.find("\n", i)
    j = len(html) if j < 0 else j
    return html[:i], json.loads(html[i:j].rstrip().rstrip(";")), ";" + html[j:]


def page_file(path: str, st: os.stat_result) -> Path:
    k = hashlib.sha1(f"{canon(path)}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:20]
    return CACHE / "pages" / f"{k}.html"


def lighten(path: str, html: str | None = None) -> tuple[Path, list[str]]:
    """Write the light version of a video: every base64 data URI in DATA becomes /asset/<sha1>.<ext>. The browser fetches
    those separately and keeps them in its cache (immutable) instead of parsing 10-30 MB of html every time. The file
    itself stays self-contained. Returns the path of the light html and the assets it uses."""
    st = os.stat(path)
    out = page_file(path, st)
    head, data, tail = split_data(html if html is not None else Path(path).read_text(encoding="utf-8"))
    (CACHE / "assets").mkdir(parents=True, exist_ok=True)
    used: set[str] = set()

    def walk(x):
        if isinstance(x, dict):
            return {k: walk(v) for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v) for v in x]
        if isinstance(x, str) and x.startswith("data:") and ";base64," in x[:60]:
            ext = ASSET_EXT.get(x[5:x.index(";")])
            if not ext:
                return x
            raw = base64.b64decode(x[x.index(",") + 1:])
            name = f"{hashlib.sha1(raw).hexdigest()}.{ext}"
            f = CACHE / "assets" / name
            if not f.exists():
                tmp = f.with_suffix(f".{os.getpid()}.tmp")
                tmp.write_bytes(raw)
                os.replace(tmp, f)
            used.add(name)
            return f"/asset/{name}"
        return x

    light = walk(data)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(head + embed(light) + tail, encoding="utf-8")
    os.replace(tmp, out)
    return out, sorted(used)


def prune_cache(con) -> None:
    """Remove light pages and assets that no indexed video uses any more."""
    pages, assets = set(), set()
    for p, a in con.execute("SELECT path, assets FROM videos").fetchall():
        try:
            pages.add(page_file(p, os.stat(p)).name)
        except OSError:
            pass
        assets |= set(json.loads(a or "[]"))
    for sub, keep in (("pages", pages), ("assets", assets)):
        d = CACHE / sub
        if d.is_dir():
            for f in d.iterdir():
                if f.name not in keep:
                    f.unlink(missing_ok=True)


def topic_of(path: str, data: dict) -> tuple[str, str]:
    """Topic = the folder with the nearest project profile; folder = the path from there to the source of the video."""
    vdir = Path(path).parent
    src = vdir.parent if vdir.name == VIDEO_DIR else vdir
    topic, folder = src.name, ""
    for d in [src, *src.parents]:
        if d == Path.home() or d == d.parent:
            break
        if (d / PROJECT_PROFILE).is_file():
            topic, folder = d.name, src.relative_to(d).as_posix()
            break
    return data.get("topic") or topic, "" if folder == "." else folder


def thumbnail(data: dict) -> tuple[bytes | None, str | None]:
    els = [el for sc in data["scenes"] for b in sc["beats"] for el in b.get("add", [])]
    figs = [el for el in els if el.get("type") == "figure" and str(el.get("src", "")).startswith("data:")]
    marked = {el.get("target") for el in els if el.get("type") == "mark"} - {None}

    def png(f) -> bytes:
        return base64.b64decode(f["src"].split(",", 1)[1])

    def wide_enough(raw: bytes) -> bool:  # no narrow strip or long column: those look bad in 16:9
        w, h = int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")
        return raw[:8] == b"\x89PNG\r\n\x1a\n" and h > 0 and 0.9 <= w / h <= 2.6

    # the first marked figure with a usable shape, else any figure with such a shape, else the first one
    ordered = [f for f in figs if f.get("id") in marked] + [f for f in figs if f.get("id") not in marked]
    raw = next((r for r in map(png, ordered) if wide_enough(r)), None) or (png(ordered[0]) if ordered else None)
    if not raw:
        return None, None
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(raw)).convert("RGB")
        img.thumbnail((900, 900))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=82)
        return buf.getvalue(), "image/jpeg"
    except Exception:  # no Pillow in this Python: the png itself, only larger
        return raw, "image/png"


def index(con, path: str) -> None:
    st = os.stat(path)
    html = Path(path).read_text(encoding="utf-8")
    data = split_data(html)[1]
    t, starts, scenes, quizzes = 0.0, [], [], 0
    for sc in data["scenes"]:
        scenes.append({"heading": sc.get("heading") or "", "chapter": sc.get("chapter") or "", "start": round(t, 1),
                       "text": " ".join(b.get("say", "").strip() for b in sc["beats"]).strip()})
        for b in sc["beats"]:
            starts.append(round(t, 1))
            t += float(b.get("dur") or 0)
            quizzes += sum(el.get("type") == "quiz" for el in b.get("add", []))
    topic, folder = topic_of(path, data)
    thumb, thumb_type = thumbnail(data)
    try:
        assets = json.dumps(lighten(path, html)[1])
    except Exception as e:  # then serve_video serves the file itself
        print(f"  no light version of {path}: {e}", file=sys.stderr)
        assets = None
    row = (path, st.st_mtime, st.st_size, data.get("title", Path(path).stem), data.get("subtitle", ""),
           data.get("lang", ""), topic, folder, round(t, 1), len(scenes), quizzes, json.dumps(starts),
           json.dumps(scenes, ensure_ascii=False), thumb, thumb_type)
    vid = con.execute(
        """INSERT INTO videos (path, mtime, size, title, subtitle, lang, topic, folder, duration, chapters, quizzes,
                               starts, scenes, thumb, thumb_type, assets) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(path) DO UPDATE SET mtime=excluded.mtime, size=excluded.size, title=excluded.title,
             subtitle=excluded.subtitle, lang=excluded.lang, topic=excluded.topic, folder=excluded.folder,
             duration=excluded.duration, chapters=excluded.chapters, quizzes=excluded.quizzes, starts=excluded.starts,
             scenes=excluded.scenes, thumb=excluded.thumb, thumb_type=excluded.thumb_type,
             assets=excluded.assets
           RETURNING id""", (*row, assets)).fetchone()[0]
    con.execute("DELETE FROM search WHERE video = ?", (vid,))
    con.executemany("INSERT INTO search (heading, body, video, scene) VALUES (?,?,?,?)",
                    [(s["heading"], s["text"], vid, i) for i, s in enumerate(scenes)])


_lock = threading.Lock()
_last_scan = 0.0


def scan(con, verbose: bool = False, force: bool = False) -> dict:
    global _last_scan
    with _lock:
        if not force and time.time() - _last_scan < RESCAN_AFTER:
            return {}
        paths = candidates(con)
        known = {p: (m, s) for p, m, s in con.execute("SELECT path, mtime, size FROM videos")}
        gone = known.keys() - paths
        for p in gone:
            (vid,) = con.execute("SELECT id FROM videos WHERE path = ?", (p,)).fetchone()
            con.execute("DELETE FROM search WHERE video = ?", (vid,))
            con.execute("DELETE FROM videos WHERE id = ?", (vid,))
        todo = []
        for p in paths:
            st = os.stat(p)
            if known.get(p) != (st.st_mtime, st.st_size):
                todo.append(p)
        errors = 0
        for i, p in enumerate(sorted(todo), 1):
            try:
                index(con, p)
                if verbose:
                    print(f"  {i}/{len(todo)}  {p}", file=sys.stderr)
            except Exception as e:  # e.g. a video that build.py is still writing
                errors += 1
                print(f"  skipped: {p}: {e}", file=sys.stderr)
        con.commit()
        if todo or gone:
            prune_cache(con)
        _last_scan = time.time()
        return {"videos": len(paths) - errors, "indexed": len(todo) - errors, "removed": len(gone), "errors": errors}


# ---------- typing ----------

TYPER = ASSETS / "typer.html"


def typing_text(path: str) -> Path | None:
    """The typing text of a video: <source>/explainer-video/explainer_<label>_<lang>.html -> <source>/typing/<label>.txt."""
    p = Path(path)
    m = re.fullmatch(VIDEO_PREFIX + r"(.+?)(?:_[a-z]{2})?\.html", p.name)
    if not m:
        return None
    src = p.parent.parent if p.parent.name == VIDEO_DIR else p.parent
    t = src / "typing" / f"{m[1]}.txt"
    return t if t.is_file() else None


def is_calc(line: str) -> bool:
    """A line that starts with "|" is not typed: a calculation or numbers to read."""
    return line.startswith("|")


def typing_blocks(t: Path) -> list[dict]:
    """Blocks are the pieces between empty lines; the first line is the title. The key is a hash of the typed text, so
    after an edit only the changed blocks count as new (a changed calculation line does not).
    Calculation lines ("| ...") are not in "text" but in "calc" (figure panel) and, in place, in "full" (reading mode)."""
    raw = t.read_text(encoding="utf-8").replace("\r\n", "\n")
    out, seen = [], {}
    for part in re.split(r"\n[ \t]*\n", raw):
        lines = [ln.rstrip() for ln in part.strip("\n").split("\n")]
        body = "\n".join(ln for ln in lines if not is_calc(ln)).strip()
        if not body:
            continue
        h = hashlib.sha1(body.encode("utf-8")).hexdigest()[:12]
        n = seen.get(h, 0)
        seen[h] = n + 1
        b = {"h": f"{h}-{n}" if n else h, "title": body.split("\n", 1)[0], "text": body}
        calc = [ln[1:].strip() for ln in lines if is_calc(ln)]
        if calc:
            b["calc"], b["full"] = calc, "\n".join(lines).strip()
        out.append(b)
    return out


def typing_counts(con, t: Path) -> dict[str, int]:
    return dict(con.execute("SELECT block, count(*) FROM typing_log WHERE text = ? GROUP BY block", (str(t),)).fetchall())


def typing_summary(con, path: str) -> dict | None:
    t = typing_text(path)
    if not t:
        return None
    try:
        blocks = typing_blocks(t)
    except OSError:
        return None
    c = typing_counts(con, t)
    n = [c.get(b["h"], 0) for b in blocks]
    rounds = min(n) if n else 0
    return {"blocks": len(n), "done": sum(x > 0 for x in n), "rounds": rounds, "ahead": sum(x > rounds for x in n)}


IMG_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
             ".svg": "image/svg+xml"}


def typing_figs(t: Path, blocks: list[dict]) -> tuple[list[dict], dict[str, list[int]]]:
    """Figures per block from <label>.figs.json: {"blocks": {"<block title>": [{"src": "<path>", "caption": ".."}]}}.
    Paths are relative to the typing folder and must stay inside the folder above it."""
    f = t.with_suffix(".figs.json")
    if not f.is_file():
        return [], {}
    try:
        spec = json.loads(f.read_text(encoding="utf-8")).get("blocks", {})
    except (ValueError, AttributeError):
        return [], {}
    top = t.parent.parent.resolve()
    figs, index, per = [], {}, {}
    for b in blocks:
        for e in spec.get(b["title"], []):
            e = {"src": e} if isinstance(e, str) else e
            p = (t.parent / str(e.get("src", ""))).resolve()
            if p.suffix.lower() not in IMG_TYPES or top not in p.parents or not p.is_file():
                continue
            if p not in index:
                index[p] = len(figs)
                figs.append({"path": p, "caption": str(e.get("caption", ""))})
            per.setdefault(b["h"], []).append(index[p])
    return figs, per


def typing_page(con, vid: int, path: str, title: str) -> bytes | None:
    t = typing_text(path)
    if not t:
        return None
    blocks = typing_blocks(t)
    pos = con.execute("SELECT block FROM typing_pos WHERE text = ?", (str(t),)).fetchone()
    figs, per = typing_figs(t, blocks)
    hist = con.execute(
        """SELECT min(at), count(*), sum(secs), sum(chars), sum(keys), sum(errors), sum(wrong) FROM typing_log
           WHERE text = ? GROUP BY session ORDER BY min(at) DESC LIMIT 30""", (str(t),)).fetchall()
    data = {"id": vid, "title": title, "file": t.name, "blocks": blocks, "counts": typing_counts(con, t),
            "resume": pos[0] if pos else None,
            "figs": [{"src": f"/tfig/{vid}/{i}", "caption": f["caption"]} for i, f in enumerate(figs)], "blockFigs": per,
            "history": [dict(zip(["at", "blocks", "secs", "chars", "keys", "errors", "wrong"], r, strict=True)) for r in hist]}
    return TYPER.read_text(encoding="utf-8").replace("/*__DATA__*/null", embed(data), 1).encode("utf-8")


def typing_texts(con) -> list[dict]:
    """All typing texts (one per text file) with progress, for /type and /stats."""
    out, seen = [], set()
    for vid, path, title, topic, folder in con.execute(
            "SELECT id, path, title, topic, folder FROM videos ORDER BY lang = 'en' DESC, id").fetchall():
        t = typing_text(path)
        if not t or str(t) in seen:
            continue
        seen.add(str(t))
        try:
            blocks = typing_blocks(t)
        except OSError:
            continue
        c = typing_counts(con, t)
        n = [c.get(b["h"], 0) for b in blocks]
        rounds = min(n) if n else 0
        last = con.execute("""SELECT max(at), sum(chars), sum(wrong), sum(secs) FROM typing_log WHERE text = ? AND session =
                              (SELECT session FROM typing_log WHERE text = ? ORDER BY at DESC LIMIT 1)""", (str(t), str(t))).fetchone()
        out.append({"id": vid, "title": title, "topic": topic, "folder": folder, "label": t.stem, "text": str(t),
                    "blocks": len(n), "done": sum(x > 0 for x in n), "rounds": rounds, "ahead": sum(x > rounds for x in n),
                    "words": round(sum(len(b["text"]) for b in blocks) / 5), "last_at": last[0], "last_chars": last[1] or 0,
                    "last_wrong": last[2] or 0, "last_secs": last[3] or 0})
    return out


def stats_data(con) -> dict:
    videos = con.execute("SELECT id, path, title, topic, duration, watched FROM videos").fetchall()
    by_path = {p: (i, t, tp) for i, p, t, tp, _, _ in videos}
    texts = typing_texts(con)
    by_text = {t["text"]: t for t in texts}
    watch = []
    for p, day, secs, last in con.execute("SELECT path, day, secs, last FROM watch_log ORDER BY last"):
        vid, title, topic = by_path.get(p, (None, Path(p).stem, ""))
        watch.append({"video": vid, "title": title, "topic": topic, "day": day, "secs": secs, "last": last})
    sessions = []
    for text, at, blocks, secs, chars, keys, errors, wrong in con.execute(
            """SELECT text, min(at), count(*), sum(secs), sum(chars), sum(keys), sum(errors), sum(wrong) FROM typing_log
               GROUP BY session, text ORDER BY min(at)"""):
        t = by_text.get(text)
        sessions.append({"video": t["id"] if t else None, "title": t["title"] if t else Path(text).stem,
                         "topic": t["topic"] if t else "", "at": at, "blocks": blocks, "secs": secs, "chars": chars,
                         "keys": keys, "errors": errors, "wrong": wrong})
    since = con.execute("SELECT min(first) FROM watch_log").fetchone()[0]
    return {"videos": [{"id": i, "title": t, "topic": tp, "duration": d, "watched": w} for i, _, t, tp, d, w in videos],
            "texts": [{k: t[k] for k in ("id", "title", "topic", "blocks", "done")} for t in texts],
            "watch": watch, "sessions": sessions, "watch_since": since}


# ---------- search ----------

def search(con, q: str) -> list[dict]:
    words = [w.replace('"', "") for w in q.split() if w.replace('"', "")]
    if not words:
        return []
    match = " ".join(f'"{w}"*' for w in words)
    rows = con.execute(
        """SELECT video, scene, heading, snippet(search, 1, char(2), char(3), '…', 14) FROM search
           WHERE search MATCH ? ORDER BY rank LIMIT 80""", (match,)).fetchall()
    return [{"video": v, "scene": s, "heading": h, "snippet": sn} for v, s, h, sn in rows]


# ---------- pages ----------

def video_list(con) -> list[dict]:
    rows = con.execute("""SELECT id, path, mtime, title, subtitle, lang, topic, folder, duration, chapters, quizzes, starts,
                                 thumb IS NOT NULL, watched FROM videos""").fetchall()
    keys = ["id", "path", "mtime", "title", "subtitle", "lang", "topic", "folder", "duration", "chapters", "quizzes",
            "starts", "thumb", "watched"]
    out = []
    for r in rows:
        v = dict(zip(keys, r, strict=True))
        v["starts"] = json.loads(v["starts"])
        v["thumb"] = bool(v["thumb"])
        v["typing"] = typing_summary(con, v["path"])
        out.append(v)
    return out


def embed(obj) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c")


def page(which: str, title: str, data: dict) -> bytes:
    body, script = {"library": (LIBRARY, LIBRARY_JS), "watch": (WATCH, WATCH_JS), "typeindex": (TYPEINDEX, TYPEINDEX_JS),
                    "stats": (STATS, STATS_JS)}[which]
    html = (PAGE.replace("__TITLE__", title).replace("__BODY__", body).replace("__SCRIPT__", script)
            .replace("/*__DATA__*/null", embed(data), 1))
    return html.encode("utf-8")


# Added to every video while serving it, so the library can jump to a chapter and sees where you are. It uses the global
# functions of the player, so a video does not have to be rebuilt for it.
INJECT = """<script>/* library */
(() => {
  // Light version: audio and figures are separate files at /asset/. Fetch them ahead, from the current chapter on, so the
  // next chapter is ready. They stay in the browser cache (immutable).
  if (typeof DATA !== "undefined") setTimeout(async () => {
    const from = typeof cur === "number" && typeof beats !== "undefined" ? beats[cur].si : 0;
    const order = [...DATA.scenes.slice(from), ...DATA.scenes.slice(0, from)];
    const urls = new Set();
    for (const sc of order) for (const b of sc.beats) {
      if (typeof b.audio === "string" && b.audio.startsWith("/asset/")) urls.add(b.audio);
      for (const el of b.add || []) if (typeof el.src === "string" && el.src.startsWith("/asset/")) urls.add(el.src);
    }
    for (const u of urls) { try { await (await fetch(u, { priority: "low" })).arrayBuffer(); } catch (e) { return; } }
  }, 800);
  // Watch time (stats): every second counts while the player plays and the page is visible; sent every 20 s and on leaving.
  if (typeof playing !== "undefined" && location.pathname.startsWith("/video/")) {
    let pending = 0;
    const flush = () => { if (pending < 1) return; const secs = Math.round(pending); pending = 0;
      fetch("/api/watchlog/" + location.pathname.split("/")[2], { method: "POST", keepalive: true,
        headers: { "X-Explainer-Video": "1" }, body: JSON.stringify({ secs }) }).catch(() => {}); };
    setInterval(() => { if (playing && document.visibilityState === "visible") pending++; if (pending >= 20) flush(); }, 1000);
    addEventListener("pagehide", flush);
    document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flush(); });
  }
  if (parent === window || typeof beats === "undefined") return;
  addEventListener("message", e => {
    if (e.origin !== location.origin || !e.data || e.data.evGoto == null) return;
    const si = Math.max(0, Math.min(DATA.scenes.length - 1, e.data.evGoto));
    document.querySelector("#start").style.display = "none";
    enter(beats.findIndex(x => x.si === si), false);
    if (e.data.play) play();
  });
  let last = -1, lastPlaying = null;
  setInterval(() => {
    if (cur === last && playing === lastPlaying) return;
    last = cur; lastPlaying = playing;
    parent.postMessage({ evPos: cur, si: beats[cur].si, playing, beats: beats.length }, location.origin);
  }, 300);
})();
</script>"""


# The policy of the player, also for a video that does not bring it itself.
VIDEO_POLICY = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; "
                "media-src 'self' data:; font-src data:; connect-src 'self'; form-action 'none'; frame-ancestors 'self'")


NOT_IN_LIBRARY = f"""This video is not in your library.

build.py adds every video that it builds. To add other videos, put them in a folder named "{VIDEO_DIR}" and run

    python library.py --root <the folder above it>

Then open the link again. Only add videos that you trust: a video can read the data of your library.
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "study-explainer-video-library"

    def log_message(self, fmt, *args):  # quiet
        pass

    def send(self, body: bytes, ctype: str = "text/html; charset=utf-8", status: int = 200, headers: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, obj, status: int = 200):
        self.send(json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", status)

    def not_found(self):
        self.send(b"not found", "text/plain; charset=utf-8", 404)

    def row(self, con, vid: str, cols: str):
        return con.execute(f"SELECT {cols} FROM videos WHERE id = ?", (vid,)).fetchone() if vid.isdigit() else None

    def do_HEAD(self):
        self.do_GET()

    def refused(self) -> bool:
        """Other websites must not reach the library. The Host check stops DNS rebinding (a site that points its own name at
        127.0.0.1). Sec-Fetch-Site stops requests that a page elsewhere makes by itself. A link that you click there does work,
        because the link of build.py is often in a chat in the browser. So a GET must never add or change anything that a
        website could choose."""
        h = self.headers
        clicked = (self.command, h.get("Sec-Fetch-Mode"), h.get("Sec-Fetch-Dest"), h.get("Sec-Fetch-User")) == \
            ("GET", "navigate", "document", "?1")
        ok = (h.get("Host") or "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost") and \
            (h.get("Sec-Fetch-Site") not in ("cross-site", "same-site") or clicked)
        if not ok:
            self.send(b"forbidden", "text/plain; charset=utf-8", 403)
        return not ok

    def do_GET(self):
        if self.refused():
            return
        url = urlparse(self.path)
        parts = [p for p in url.path.split("/") if p]
        qs = parse_qs(url.query)
        con = connect()
        try:
            if not parts:
                scan(con)
                self.send(page("library", "Explainer videos", {"videos": video_list(con)}))
            elif parts[0] == "watch" and len(parts) == 2:
                scan(con)
                r = self.row(con, parts[1], "scenes")
                if not r:
                    return self.redirect("/")
                self.send(page("watch", "Explainer video", {"id": int(parts[1]), "scenes": json.loads(r[0]),
                                                            "videos": video_list(con)}))
            elif parts == ["type"]:
                scan(con)
                self.send(page("typeindex", "Type", {"texts": typing_texts(con), "nav": "type"}))
            elif parts == ["stats"]:
                scan(con)
                self.send(page("stats", "Stats", {**stats_data(con), "nav": "stats"}))
            elif parts[0] == "type" and len(parts) == 2:
                r = self.row(con, parts[1], "path, title")
                body = typing_page(con, int(parts[1]), *r) if r else None
                if not body:
                    return self.redirect(f"/watch/{parts[1]}" if r else "/")
                self.send(body, headers={"Cache-Control": "no-cache"})
            elif parts[0] == "tfig" and len(parts) == 3 and parts[2].isdigit():
                r = self.row(con, parts[1], "path")
                t = typing_text(r[0]) if r else None
                figs = typing_figs(t, typing_blocks(t))[0] if t else []
                i = int(parts[2])
                if i >= len(figs):
                    return self.not_found()
                p = figs[i]["path"]
                self.send(p.read_bytes(), IMG_TYPES[p.suffix.lower()], headers={"Cache-Control": "max-age=300"})
            elif parts[0] == "video" and len(parts) == 2:
                r = self.row(con, parts[1], "path")
                if not r or not os.path.isfile(r[0]):
                    return self.not_found()
                self.serve_video(r[0])
            elif parts[0] == "asset" and len(parts) == 2 and ASSET_NAME.match(parts[1]):
                self.serve_asset(CACHE / "assets" / parts[1])
            elif parts[0] == "thumb" and len(parts) == 2:
                r = self.row(con, parts[1], "thumb, thumb_type")
                if not r or not r[0]:
                    return self.not_found()
                self.send(r[0], r[1], headers={"Cache-Control": "max-age=31536000, immutable"})
            elif parts == ["api", "search"]:
                self.json(search(con, (qs.get("q") or [""])[0]))
            elif parts == ["open"]:
                # /open?path=<path to explainer_*.html>: show a video that the library has. It never adds one: a video runs
                # on this origin, and the path can come from a link on any website.
                scan(con, force=True)  # build.py may have registered it a moment ago
                vid = find_video(con, (qs.get("path") or [""])[0])
                if vid is None:
                    return self.send(NOT_IN_LIBRARY.encode("utf-8"), "text/plain; charset=utf-8", 404)
                self.redirect(f"/watch/{vid}")
            else:
                self.not_found()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            con.close()

    def do_POST(self):
        # Read the body before any answer: closing with unread data makes Windows reset the connection.
        length = self.headers.get("Content-Length") or "0"
        if not length.isdigit() or int(length) > 65536:
            self.close_connection = True
            return self.send(b"too large", "text/plain; charset=utf-8", 413)
        body = self.rfile.read(int(length)) or b"{}"
        if self.refused():
            return
        # A header of our own forces a CORS preflight, so another website cannot start these actions.
        if self.headers.get("X-Explainer-Video") != "1":
            return self.send(b"forbidden", "text/plain; charset=utf-8", 403)
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        con = connect()
        try:
            if parts == ["api", "rescan"]:
                self.json(scan(con, force=True))
            elif parts[:2] == ["api", "watched"] and len(parts) == 3 and parts[2].isdigit():
                on = bool(json.loads(body).get("watched"))
                with con:
                    cur = con.execute("UPDATE videos SET watched = ? WHERE id = ?", (time.time() if on else None, int(parts[2])))
                if not cur.rowcount:
                    return self.not_found()
                self.json({"watched": on})
            elif parts[:2] == ["api", "watchlog"] and len(parts) == 3:
                r = self.row(con, parts[2], "path")
                if not r:
                    return self.not_found()
                secs = max(0.0, min(float(json.loads(body).get("secs") or 0), 120.0))
                now = time.time()
                if secs:
                    with con:
                        con.execute("""INSERT INTO watch_log VALUES (?,?,?,?,?) ON CONFLICT(path, day) DO UPDATE SET
                                       secs = secs + excluded.secs, last = excluded.last""",
                                    (r[0], time.strftime("%Y-%m-%d", time.localtime(now)), secs, now, now))
                self.json({"ok": True})
            elif parts[:2] == ["api", "type"] and len(parts) == 3:
                r = self.row(con, parts[2], "path")
                t = typing_text(r[0]) if r else None
                if not t:
                    return self.not_found()
                d = json.loads(body)
                now = time.time()
                with con:
                    con.execute("""INSERT INTO typing_log (text, block, session, at, secs, chars, keys, errors, wrong)
                                   VALUES (?,?,?,?,?,?,?,?,?)""",
                                (str(t), str(d["block"]), str(d.get("session") or ""), now, float(d.get("secs") or 0),
                                 int(d.get("chars") or 0), int(d.get("keys") or 0), int(d.get("errors") or 0),
                                 int(d.get("wrong") or 0)))
                    con.execute("INSERT OR REPLACE INTO typing_pos VALUES (?,?,?)", (str(t), d.get("next"), now))
                self.json({"ok": True})
            elif parts[:2] == ["api", "reveal"] and len(parts) == 3:
                r = self.row(con, parts[2], "path")
                if not r:
                    return self.not_found()
                reveal(r[0])
                self.json({"ok": True})
            else:
                self.not_found()
        finally:
            con.close()

    def redirect(self, to: str):
        self.send(b"", status=302, headers={"Location": to})

    def serve_video(self, path: str):
        st = os.stat(path)
        last_mod = formatdate(st.st_mtime, usegmt=True)
        since = self.headers.get("If-Modified-Since")
        try:
            if since and int(parsedate_to_datetime(since).timestamp()) >= int(st.st_mtime):
                return self.send(b"", status=304, headers={"Last-Modified": last_mod})
        except (TypeError, ValueError):
            pass
        light = page_file(path, st)
        if not light.is_file():
            try:  # not indexed since the last change: make it now
                light = lighten(path)[0]
            except Exception:
                light = Path(path)
        html = light.read_bytes()
        i = html.rfind(b"</body>")
        if i >= 0:
            html = html[:i] + INJECT.encode("utf-8") + html[i:]
        self.send(html, headers={"Last-Modified": last_mod, "Cache-Control": "no-cache", "Content-Security-Policy": VIDEO_POLICY})

    def serve_asset(self, f: Path):
        if not f.is_file():
            return self.not_found()
        size = f.stat().st_size
        ctype = ASSET_TYPE[f.suffix[1:]]
        headers = {"Cache-Control": "public, max-age=31536000, immutable", "Accept-Ranges": "bytes"}
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m and (m[1] or m[2]):  # audio: seeking asks for a part
            a, b = (int(m[1]), int(m[2] or size - 1)) if m[1] else (max(0, size - int(m[2])), size - 1)
            b = min(b, size - 1)
            if a > b:
                return self.send(b"", ctype, 416, {"Content-Range": f"bytes */{size}"})
            with open(f, "rb") as fh:
                fh.seek(a)
                body = fh.read(b - a + 1)
            return self.send(body, ctype, 206, {**headers, "Content-Range": f"bytes {a}-{b}/{size}"})
        self.send(f.read_bytes(), ctype, headers=headers)


def reveal(path: str) -> None:
    if sys.platform == "win32":
        subprocess.Popen(f'explorer /select,"{path}"')
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


# ---------- autostart (Windows) ----------

def autostart(on: bool, port: int) -> None:
    if sys.platform != "win32":
        sys.exit("--autostart only works on Windows. Elsewhere, add this command to your login items:\n"
                 f'  "{sys.executable}" "{Path(__file__).resolve()}" --port {port}')
    startup = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    vbs = startup / "study-explainer-video-library.vbs"
    if not on:
        vbs.unlink(missing_ok=True)
        print(f"removed: {vbs}")
        return
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe") if exe.with_name("pythonw.exe").exists() else exe
    cmd = f'""{pyw}"" ""{Path(__file__).resolve()}"" --port {port}'
    vbs.write_text(f'CreateObject("WScript.Shell").Run "{cmd}", 0, False\n', encoding="utf-16")  # the only Unicode that Windows Script Host reads
    print(f"written: {vbs}\nThe library now starts when you log on (http://127.0.0.1:{port}). Run this again after an update "
          "of the plugin: every version has its own folder.")


# ---------- html ----------

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='8' fill='%234a63d9'/%3E%3Cpath d='M12 9l12 7-12 7z' fill='white'/%3E%3C/svg%3E">
<style>
:root { --bg: #ffffff; --fg: #0f0f0f; --muted: #606060; --chip: #f2f2f2; --chip-hover: #e5e5e5; --line: #e5e5e5;
  --accent: #4a63d9; --card-hover: #f2f2f2; --mark: #fff3a3; --thumb-bg: #ffffff; --shadow: 0 1px 2px rgba(0,0,0,.06); }
@media (prefers-color-scheme: dark) {
  :root { --bg: #0f0f0f; --fg: #f1f1f1; --muted: #aaaaaa; --chip: #272727; --chip-hover: #3a3a3a; --line: #303030;
    --card-hover: #1d1d1d; --mark: #6b5a00; --thumb-bg: #f4f4f4; --shadow: none; }
}
* { box-sizing: border-box; }
[hidden] { display: none !important; }
html, body { margin: 0; background: var(--bg); color: var(--fg); font: 14px/1.4 "Segoe UI", Roboto, system-ui, sans-serif; }
a { color: inherit; text-decoration: none; }
button, select, input { font: inherit; color: inherit; }
mark { background: var(--mark); color: inherit; border-radius: 2px; padding: 0 1px; }

.top { position: sticky; top: 0; z-index: 10; display: flex; align-items: center; gap: 16px; height: 56px; padding: 0 16px;
  background: var(--bg); }
.logo { display: flex; align-items: center; gap: 6px; font-weight: 700; font-size: 19px; letter-spacing: -.5px; white-space: nowrap; }
.logo .play { display: grid; place-items: center; width: 30px; height: 21px; border-radius: 6px; background: var(--accent);
  color: #fff; font-size: 10px; }
.logo small { font-weight: 400; color: var(--muted); font-size: 12px; margin-left: 2px; }
.search { flex: 1; min-width: 0; max-width: 640px; margin: 0 auto; display: flex; position: relative; }
.search input { width: 100%; height: 40px; padding: 0 44px 0 16px; border: 1px solid var(--line); border-radius: 20px;
  background: var(--bg); outline: none; }
.search input:focus { border-color: #1c62b9; }
.search kbd { position: absolute; right: 14px; top: 10px; font-size: 12px; line-height: 18px; color: var(--muted); border: 1px solid var(--line);
  border-radius: 4px; padding: 0 6px; }
.iconbtn { width: 40px; height: 40px; border: 0; border-radius: 50%; background: transparent; cursor: pointer; font-size: 18px; flex: none; }
.iconbtn:hover { background: var(--chip); }
.iconbtn.spin { animation: spin 1s linear infinite; }
/* typing overview and stats */
:root { --series-1: #2a78d6; --series-2: #eb6834; }
@media (prefers-color-scheme: dark) { :root { --series-1: #3987e5; --series-2: #d95926; } }
.navlink { flex: none; padding: 8px 12px; border-radius: 18px; font-weight: 500; white-space: nowrap; }
.navlink:hover { background: var(--chip); }
.navlink.on { background: var(--chip); }
main.narrow { max-width: 1100px; }
.trow { display: grid; grid-template-columns: minmax(0, 1fr) 160px 110px 230px; gap: 16px; align-items: center; padding: 10px 12px; border-radius: 10px; }
.trow:hover { background: var(--card-hover); }
.ttitle { display: flex; flex-direction: column; min-width: 0; }
.ttitle b { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600; }
.tbar { height: 6px; border-radius: 3px; background: var(--chip); overflow: hidden; }
.tbar i { display: block; height: 100%; background: var(--series-2); border-radius: 3px; }
.tnum { font-variant-numeric: tabular-nums; }
.tlast { text-align: right; white-space: nowrap; }
.tgroup { margin: 18px 0 28px; }
.tgroup h3 { display: flex; align-items: center; gap: 10px; font-size: 16px; margin: 0 0 6px; }
.tgroup h3 .meta { font-weight: 400; }
.tcont { padding: 10px 12px 4px; margin-bottom: 8px; }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(165px, 1fr)); gap: 12px; margin-bottom: 18px; }
.tile { background: var(--chip); border-radius: 12px; padding: 12px 14px; }
.tile b { display: block; font-size: 24px; font-weight: 600; margin: 2px 0; font-variant-numeric: tabular-nums; }
.chartbox { margin: 0 0 22px; border: 1px solid var(--line); border-radius: 12px; padding: 14px 16px; }
.chead { display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; margin-bottom: 8px; }
.chead h3 { margin: 0; font-size: 15px; flex: 1; }
.legend { display: flex; gap: 14px; color: var(--muted); font-size: 13px; }
.sw { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; vertical-align: -1px; }
.sw.s1 { background: var(--series-1); } .sw.s2 { background: var(--series-2); }
.chart svg { width: 100%; height: auto; display: block; }
.chart .grid { stroke: var(--line); stroke-width: 1; }
.chart .base { stroke: var(--muted); stroke-width: 1; opacity: .6; }
.chart .ax { fill: var(--muted); font-size: 11px; }
.chart .lbl { fill: var(--fg); font-size: 12px; font-weight: 600; }
.chart .s1f { fill: var(--series-1); } .chart .s2f { fill: var(--series-2); }
.chart .s1l { fill: none; stroke: var(--series-1); stroke-width: 2; stroke-linejoin: round; }
.chart .s1d { fill: var(--series-1); stroke: var(--bg); stroke-width: 2; }
.chart .hit { fill: transparent; }
.chart .hit:hover { fill: var(--fg); fill-opacity: .04; }
.chart .cross { stroke: var(--muted); stroke-dasharray: 3 3; }
.tip { position: fixed; z-index: 50; pointer-events: none; background: var(--bg); border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px;
  box-shadow: 0 4px 16px rgba(0,0,0,.18); font-size: 13px; line-height: 1.5; max-width: 320px; }
.stable { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
.stable th, .stable td { text-align: right; padding: 8px 10px; border-bottom: 1px solid var(--line); white-space: nowrap; }
.stable th { color: var(--muted); font-weight: 500; font-size: 13px; }
.stable th:first-child, .stable td:first-child { text-align: left; white-space: normal; }
.stable td:first-child { display: flex; align-items: center; gap: 8px; }
.tday { font-weight: 600; margin: 14px 0 4px; text-transform: capitalize; }
.tev { display: grid; grid-template-columns: 52px 1fr; gap: 8px; padding: 3px 0; }
.tev a { font-weight: 500; }
.tev a:hover { text-decoration: underline; }
@media (max-width: 760px) { .trow { grid-template-columns: 1fr 90px; } .trow .tnum, .trow .tlast { display: none; } }

@keyframes spin { to { transform: rotate(360deg); } }

.chips { display: flex; gap: 12px; overflow-x: auto; padding: 8px 16px; scrollbar-width: none; }
.chips:empty { display: none; }
.chip { flex: none; border: 0; border-radius: 8px; padding: 6px 12px; background: var(--chip); cursor: pointer; font-weight: 500; white-space: nowrap; }
.chip:hover { background: var(--chip-hover); }
.chip.on { background: var(--fg); color: var(--bg); }
.chip .n { opacity: .6; font-weight: 400; margin-left: 4px; }
.chips.sub .chip { font-size: 13px; padding: 4px 10px; background: transparent; border: 1px solid var(--line); }
.chips.sub .chip.on { background: var(--fg); border-color: var(--fg); }

main { padding: 8px 16px 48px; max-width: 2200px; margin: 0 auto; }
.bar { display: flex; align-items: center; gap: 12px; margin: 18px 0 14px; }
.bar h2 { margin: 0; font-size: 20px; flex: 1; }
.bar select { background: var(--chip); border: 0; border-radius: 8px; padding: 6px 10px; cursor: pointer; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 36px 16px; }
.shelf { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(250px, 300px); gap: 16px; overflow-x: auto; padding-bottom: 8px; }
.empty { color: var(--muted); padding: 48px 0; text-align: center; font-size: 15px; }
.empty code { background: var(--chip); padding: 2px 6px; border-radius: 4px; }

.thumb { position: relative; display: block; aspect-ratio: 16 / 9; border-radius: 12px; overflow: hidden; background: var(--thumb-bg);
  box-shadow: var(--shadow); }
.thumb img { width: 100%; height: 100%; object-fit: contain; display: block; transition: transform .2s; }
a:hover .thumb img { transform: scale(1.03); }
.thumb .fallback { position: absolute; inset: 0; display: flex; align-items: flex-end; padding: 16px; color: #fff; font-weight: 700;
  font-size: 19px; line-height: 1.2; }
.badge { position: absolute; right: 8px; bottom: 8px; background: rgba(0,0,0,.8); color: #fff; font-size: 12px; font-weight: 500;
  padding: 1px 5px; border-radius: 4px; }
.badge.left { left: 8px; right: auto; }
.prog { position: absolute; left: 0; right: 0; bottom: 0; height: 4px; background: rgba(160,160,160,.55); }
.prog i { display: block; height: 100%; background: var(--accent); }
.prog + .badge { bottom: 12px; }
.tw { position: relative; }
.markbtn { position: absolute; top: 8px; right: 8px; width: 32px; height: 32px; border: 0; border-radius: 50%; display: grid;
  place-items: center; background: rgba(0,0,0,.75); color: #fff; font-size: 15px; cursor: pointer; opacity: 0; transition: opacity .15s; }
.card:hover .markbtn, .result:hover .markbtn, .markbtn:focus-visible, .markbtn.on { opacity: 1; }
.markbtn:hover { background: #000; }
.markbtn.on { background: #2f9e5b; }
.markbtn.on:hover { background: #237a46; }
.seen .thumb img { opacity: .6; }
.pill.done { background: #2f9e5b; color: #fff; }
.typelink { display: inline-block; margin: 6px 0 0 48px; font-size: 12px; padding: 2px 8px; border-radius: 6px; text-decoration: none;
  background: var(--chip); color: var(--muted); font-family: ui-monospace, Consolas, monospace; }
.typelink:hover { background: var(--chip-hover); color: var(--fg); }
.typelink.on { color: #b8930a; }
.pill.done:hover { background: #237a46; }
.chip.toggle { font-weight: 400; }

.card { display: block; }
.info { display: flex; gap: 12px; margin-top: 12px; }
.avatar { flex: none; width: 36px; height: 36px; border-radius: 50%; display: grid; place-items: center; color: #fff; font-weight: 600; font-size: 15px; }
.info h3 { margin: 0 0 4px; font-size: 16px; line-height: 22px; font-weight: 600; display: -webkit-box; -webkit-line-clamp: 2;
  -webkit-box-orient: vertical; overflow: hidden; }
.meta { color: var(--muted); font-size: 13px; line-height: 19px; }
.meta .sep::before { content: "·"; margin: 0 5px; }

.results { display: flex; flex-direction: column; gap: 16px; max-width: 1100px; }
.result { display: grid; grid-template-columns: minmax(200px, 360px) 1fr; gap: 16px; }
.result h3 { margin: 0 0 6px; font-size: 18px; font-weight: 500; }
.hits { margin-top: 10px; display: flex; flex-direction: column; gap: 6px; }
.hit { display: block; color: var(--muted); font-size: 13px; padding: 6px 10px; border-radius: 8px; background: var(--chip); }
.hit:hover { background: var(--chip-hover); }
.hit b { color: var(--fg); font-weight: 600; }

/* watch page */
.watch { display: grid; grid-template-columns: minmax(0, 1fr) 402px; gap: 24px; padding: 0 24px 48px; max-width: 2000px; margin: 0 auto; }
.player { width: 100%; aspect-ratio: 16 / 9; max-height: calc(100vh - 150px); background: #000; border-radius: 12px; overflow: hidden; }
.player iframe { width: 100%; height: 100%; border: 0; display: block; }
.watch h1 { font-size: 20px; line-height: 28px; margin: 12px 0 8px; }
.owner { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.owner .who { flex: 1; min-width: 200px; }
.owner .who b { display: block; font-size: 16px; }
.pill { border: 0; border-radius: 18px; padding: 0 16px; height: 36px; background: var(--chip); cursor: pointer; font-weight: 500;
  display: inline-flex; align-items: center; gap: 6px; }
.pill:hover { background: var(--chip-hover); }
.pill.primary { background: var(--fg); color: var(--bg); }
.desc { background: var(--chip); border-radius: 12px; padding: 12px; margin-top: 12px; }
.desc .meta { color: var(--fg); font-weight: 600; }
.desc p { margin: 4px 0 0; white-space: pre-wrap; }
.panel { border: 1px solid var(--line); border-radius: 12px; overflow: hidden; margin-bottom: 16px; }
.panel h4 { margin: 0; padding: 12px 16px; font-size: 16px; border-bottom: 1px solid var(--line); display: flex; justify-content: space-between; }
.panel h4 span { color: var(--muted); font-weight: 400; font-size: 13px; }
.chapters { position: relative; max-height: 420px; overflow-y: auto; }
.chap { display: grid; grid-template-columns: 22px 1fr auto; gap: 10px; padding: 8px 16px; cursor: pointer; align-items: baseline; }
.chap:hover { background: var(--card-hover); }
.chap.on { background: var(--chip); }
.chap.on .num { color: var(--accent); font-weight: 700; }
.chap .num { color: var(--muted); font-size: 12px; text-align: right; }
.chap small { display: block; color: var(--muted); font-size: 12px; }
.chap time { color: #3ea6ff; font-size: 12px; }
.mini { display: grid; grid-template-columns: 168px 1fr; gap: 8px; margin-bottom: 8px; border-radius: 8px; }
.mini .thumb { border-radius: 8px; }
.mini .thumb .fallback { font-size: 12px; padding: 8px; }
.mini h3 { font-size: 14px; line-height: 20px; margin: 0 0 4px; font-weight: 600; display: -webkit-box; -webkit-line-clamp: 2;
  -webkit-box-orient: vertical; overflow: hidden; }
.mini .meta { font-size: 12px; line-height: 18px; }
.mini.now { background: var(--chip); }
.transcript section { padding: 12px 0; border-top: 1px solid var(--line); }
.transcript h3 { font-size: 15px; margin: 0 0 6px; cursor: pointer; }
.transcript h3 time { color: #3ea6ff; font-weight: 400; margin-right: 8px; font-size: 13px; }
.transcript p { margin: 0; color: var(--muted); line-height: 1.6; max-width: 900px; }
@media (max-width: 1000px) { .watch { grid-template-columns: 1fr; padding: 0 16px 48px; } }
@media (max-width: 640px) {
  .logo small, .search kbd { display: none; }
  .result { grid-template-columns: 1fr; }
  .grid { grid-template-columns: 1fr; }
}
</style></head>
<body>
<header class="top">
  <a class="logo" href="/"><span class="play">▶</span>Explainer<small>videos</small></a>
  <form class="search" id="searchform" action="/"><input id="q" name="q" type="search" placeholder="Search titles and what's said in the videos" autocomplete="off"><kbd>/</kbd></form>
  <a class="navlink" id="nav-type" href="/type" title="All typing texts, per topic">⌨ Type</a>
  <a class="navlink" id="nav-stats" href="/stats" title="What you watched and typed, and how fast">📊 Stats</a>
  <button class="iconbtn" id="rescan" title="Rescan folders">⟳</button>
</header>
__BODY__
<script>
const DATA = /*__DATA__*/null;
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = s => { s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${x}` : `${m}:${x}`; };
const hue = s => { let h = 0; for (const c of String(s)) h = (h * 31 + c.charCodeAt(0)) % 360; return h; };
const color = s => `hsl(${hue(s)} 55% 42%)`;
const nat = (a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" });
if (DATA.nav) document.querySelector("#nav-" + DATA.nav)?.classList.add("on");
const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
function ago(t) {
  const d = (t * 1000 - Date.now()) / 1000;
  for (const [u, s] of [["year", 31536000], ["month", 2592000], ["week", 604800], ["day", 86400], ["hour", 3600], ["minute", 60]])
    if (Math.abs(d) >= s) return rtf.format(Math.round(d / s), u);
  return "just now";
}
const store = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
                set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} } };
// progress as the player stores it (index of the current step)
function typeLabel(v) {
  const t = v.typing; if (!t) return "";
  const pct = n => Math.round(100 * n / Math.max(t.blocks, 1));
  if (t.rounds) return `⌨ ${t.rounds}×` + (t.ahead ? ` · ${pct(t.ahead)}%` : "");
  return t.done ? `⌨ ${pct(t.done)}%` : "⌨ Type";
}
function typeLink(v) {
  return v.typing ? `<a class="typelink ${v.typing.done ? "on" : ""}" href="/type/${v.id}" title="Type the summary (${v.typing.done}/${v.typing.blocks} blocks typed)">${typeLabel(v)}</a>` : "";
}
function progress(v) {
  if (v.watched) return 1;
  const i = parseInt(store.get("explainer:" + v.title) || "0", 10) || 0;
  if (i <= 0 || !v.starts.length) return 0;
  if (i >= v.starts.length - 1) return 1;
  return Math.min(1, v.starts[i] / (v.duration || 1));
}
function thumb(v) {
  const p = progress(v);
  const img = v.thumb ? `<img loading="lazy" src="/thumb/${v.id}?v=${v.mtime}" alt="">`
    : `<div class="fallback" style="background:linear-gradient(135deg, ${color(v.topic)}, hsl(${(hue(v.topic) + 40) % 360} 60% 28%))">${esc(v.title)}</div>`;
  return `<span class="thumb">${img}${v.lang && v.lang !== "en" ? `<span class="badge left">${esc(v.lang.toUpperCase())}</span>` : ""}` +
    (p > 0 ? `<span class="prog"><i style="width:${(p * 100).toFixed(1)}%"></i></span>` : "") +
    `<span class="badge">${p >= 1 ? "✓ watched" : fmt(v.duration)}</span></span>`;
}
// "watched" is in the database (it stays when the browser clears its storage); undoing it also clears the progress
async function setWatched(v, on) {
  const r = await fetch(`/api/watched/${v.id}`, { method: "POST", body: JSON.stringify({ watched: on }),
    headers: { "X-Explainer-Video": "1", "Content-Type": "application/json" } });
  if (!r.ok) return;
  v.watched = on ? Date.now() / 1000 : null;
  if (!on && progress(v) >= 1) store.set("explainer:" + v.title, "0");
}
const markBtn = v => { const on = progress(v) >= 1;
  return `<button class="markbtn ${on ? "on" : ""}" data-mark="${v.id}" title="${on ? "Watched · click to mark as unwatched" : "Mark as watched"}">✓</button>`; };
const avatar = t => `<span class="avatar" style="background:${color(t)}">${esc([...t][0] || "?")}</span>`;
const where = v => esc(v.topic) + (v.folder ? `<span class="sep"></span>${esc(v.folder)}` : "");
$("#rescan").onclick = async () => {
  const b = $("#rescan"); b.classList.add("spin");
  try { const r = await (await fetch("/api/rescan", { method: "POST", headers: { "X-Explainer-Video": "1" } })).json();
        if (r.indexed || r.removed) location.reload(); }
  finally { b.classList.remove("spin"); }
};
addEventListener("keydown", e => {
  if (e.key === "/" && document.activeElement !== $("#q")) { e.preventDefault(); $("#q").focus(); $("#q").select(); }
});
</script>
<script>__SCRIPT__</script>
</body></html>"""

LIBRARY = r"""
<nav class="chips" id="chips"></nav>
<nav class="chips sub" id="subchips"></nav>
<main>
  <section id="continue"></section>
  <div class="bar"><h2 id="heading"></h2>
    <button class="chip toggle" id="hideseen">Hide watched</button>
    <select id="sort" title="Sort">
      <option value="new">Newest first</option><option value="old">Oldest first</option>
      <option value="order">Lesson order</option><option value="long">Longest</option><option value="short">Shortest</option>
    </select></div>
  <div id="grid" class="grid"></div>
</main>"""

LIBRARY_JS = r"""
const V = DATA.videos;
const params = new URLSearchParams(location.search);
const state = { topic: params.get("topic") || "", folder: params.get("folder") || "", q: params.get("q") || "",
                sort: params.get("sort") || store.get("evlib:sort") || "new", hide: store.get("evlib:hide") === "1" };
$("#q").value = state.q; $("#sort").value = state.sort;

function card(v) {
  return `<div class="card ${progress(v) >= 1 ? "seen" : ""}"><div class="tw"><a href="/watch/${v.id}">${thumb(v)}</a>${markBtn(v)}</div>
    <a class="info" href="/watch/${v.id}">${avatar(v.topic)}<div>
    <h3 title="${esc(v.title)}">${esc(v.title)}</h3>
    <div class="meta">${where(v)}</div>
    <div class="meta">${v.chapters} chapters${v.quizzes ? `<span class="sep"></span>${v.quizzes} quiz${v.quizzes > 1 ? "zes" : ""}` : ""}<span class="sep"></span>${ago(v.mtime)}</div>
    </div></a>${typeLink(v)}</div>`;
}
document.addEventListener("click", async e => {
  const b = e.target.closest("[data-mark]"); if (!b) return;
  e.preventDefault();
  const v = V.find(x => x.id === +b.dataset.mark);
  await setWatched(v, progress(v) < 1);
  render();
});
$("#hideseen").onclick = () => { state.hide = !state.hide; store.set("evlib:hide", state.hide ? "1" : "0"); render(); };
function chips() {
  const topics = {};
  for (const v of V) { const t = topics[v.topic] ||= { n: 0, last: 0 }; t.n++; t.last = Math.max(t.last, v.mtime); }
  const order = Object.keys(topics).sort((a, b) => topics[b].last - topics[a].last);
  $("#chips").innerHTML = [`<button class="chip ${state.topic ? "" : "on"}" data-t="">All<span class="n">${V.length}</span></button>`,
    ...order.map(t => `<button class="chip ${state.topic === t ? "on" : ""}" data-t="${esc(t)}">${esc(t)}<span class="n">${topics[t].n}</span></button>`)].join("");
  const folders = {};
  if (state.topic) for (const v of V) if (v.topic === state.topic) { const f = v.folder.split("/")[0]; folders[f] = (folders[f] || 0) + 1; }
  const fk = Object.keys(folders).sort(nat);
  $("#subchips").innerHTML = fk.length > 1 ? [`<button class="chip ${state.folder ? "" : "on"}" data-f="">All folders</button>`,
    ...fk.map(f => `<button class="chip ${state.folder === f ? "on" : ""}" data-f="${esc(f)}">${esc(f || "(top)")}<span class="n">${folders[f]}</span></button>`)].join("") : "";
}
$("#chips").onclick = e => { const b = e.target.closest("[data-t]"); if (!b) return; state.topic = b.dataset.t; state.folder = ""; render(); };
$("#subchips").onclick = e => { const b = e.target.closest("[data-f]"); if (!b) return; state.folder = b.dataset.f; render(); };
$("#sort").onchange = () => { state.sort = $("#sort").value; store.set("evlib:sort", state.sort); render(); };

function scoped() {
  return V.filter(v => (!state.topic || v.topic === state.topic) && (!state.folder || v.folder.split("/")[0] === state.folder)
    && !(state.hide && progress(v) >= 1));
}
const sorters = { new: (a, b) => b.mtime - a.mtime, old: (a, b) => a.mtime - b.mtime, order: (a, b) => nat(a.topic + "/" + a.path, b.topic + "/" + b.path),
                  long: (a, b) => b.duration - a.duration, short: (a, b) => a.duration - b.duration };

let searchSeq = 0;
async function render() {
  const p = new URLSearchParams();
  for (const k of ["topic", "folder", "q"]) if (state[k]) p.set(k, state[k]);
  if (state.sort !== "new") p.set("sort", state.sort);
  history.replaceState(null, "", p.toString() ? "?" + p : "/");
  chips();
  const list = scoped();
  const seen = V.filter(v => progress(v) >= 1).length;
  $("#hideseen").classList.toggle("on", state.hide);
  $("#hideseen").textContent = `Hide watched${seen ? ` (${seen})` : ""}`;
  document.title = (state.q ? `${state.q} · ` : state.topic ? `${state.topic} · ` : "") + "Explainer videos";

  // continue watching: opened in the library and not finished
  const cont = !state.q ? list.filter(v => { const p = progress(v); return p > 0 && p < 1; })
    .sort((a, b) => (+store.get("evlib:opened:" + b.id) || 0) - (+store.get("evlib:opened:" + a.id) || 0)).slice(0, 8) : [];
  $("#continue").innerHTML = cont.length ? `<div class="bar"><h2>Continue watching</h2></div><div class="shelf">${cont.map(v => card(v)).join("")}</div>` : "";

  if (!state.q) {
    $("#heading").textContent = state.topic ? state.topic + (state.folder ? " / " + state.folder : "") : "All videos";
    $("#sort").style.display = "";
    $("#grid").className = "grid";
    $("#grid").innerHTML = list.length ? list.sort(sorters[state.sort] || sorters.new).map(v => card(v)).join("")
      : `<div class="empty">No videos yet. Start the library with <code>--root &lt;folder&gt;</code>, or build one with the study-explainer-video skill.</div>`;
    return;
  }
  // search: first title/topic/folder, then what is said (FTS5 on the server)
  $("#sort").style.display = "none";
  const words = state.q.toLowerCase().split(/\s+/).filter(Boolean);
  const hay = v => `${v.title} ${v.subtitle} ${v.topic} ${v.folder}`.toLowerCase();
  const meta = list.filter(v => words.every(w => hay(v).includes(w)));
  const seq = ++searchSeq;
  let hits = [];
  try { hits = await (await fetch("/api/search?q=" + encodeURIComponent(state.q))).json(); } catch (e) {}
  if (seq !== searchSeq) return;
  const byVideo = new Map();
  for (const h of hits) { if (!byVideo.has(h.video)) byVideo.set(h.video, []); byVideo.get(h.video).push(h); }
  const ids = new Set(list.map(v => v.id));
  const ordered = [...meta, ...[...byVideo.keys()].filter(id => ids.has(id) && !meta.some(v => v.id === id)).map(id => V.find(v => v.id === id))];
  const snip = s => esc(s).replace(/\u0002/g, "<mark>").replace(/\u0003/g, "</mark>");
  $("#heading").textContent = `${ordered.length} result${ordered.length === 1 ? "" : "s"} for “${state.q}”` + (state.topic ? ` in ${state.topic}` : "");
  $("#grid").className = "results";
  $("#grid").innerHTML = ordered.length ? ordered.map(v => {
    const hs = (byVideo.get(v.id) || []).slice(0, 3);
    return `<div class="result ${progress(v) >= 1 ? "seen" : ""}"><div class="tw"><a href="/watch/${v.id}">${thumb(v)}</a>${markBtn(v)}</div><div>
      <a href="/watch/${v.id}"><h3>${esc(v.title)}</h3></a>
      <div class="meta">${where(v)}<span class="sep"></span>${fmt(v.duration)}<span class="sep"></span>${ago(v.mtime)}</div>
      <div class="meta">${esc(v.subtitle)}</div>
      ${hs.length ? `<div class="hits">${hs.map(h => `<a class="hit" href="/watch/${v.id}?s=${h.scene + 1}&q=${encodeURIComponent(state.q)}"><b>${h.scene + 1}. ${esc(h.heading)}</b> — ${snip(h.snippet)}</a>`).join("")}</div>` : ""}
    </div></div>`;
  }).join("") : `<div class="empty">Nothing found.</div>`;
}
let deb;
$("#q").addEventListener("input", () => { clearTimeout(deb); deb = setTimeout(() => { state.q = $("#q").value.trim(); render(); }, 150); });
$("#searchform").onsubmit = e => { e.preventDefault(); clearTimeout(deb); state.q = $("#q").value.trim(); render(); };
addEventListener("pageshow", e => { if (e.persisted) render(); }); // back from a video: update the progress
render();
"""

TYPEINDEX = r"""
<main class="narrow">
  <div class="bar"><h2>⌨ Type</h2><span class="meta" id="tsum"></span></div>
  <div id="tcontinue"></div>
  <div id="tlist"></div>
</main>"""

TYPEINDEX_JS = r"""
const T = DATA.texts;
const pctOf = t => Math.round(100 * t.done / Math.max(t.blocks, 1));
const wpmOf = (c, w, s) => s ? Math.round((c - w) / 5 / (s / 60)) : null;
function row(t) {
  const last = t.last_at ? `last typed ${ago(t.last_at)}` : "not typed yet";
  const wpm = wpmOf(t.last_chars, t.last_wrong, t.last_secs);
  return `<a class="trow" href="/type/${t.id}">
    <div class="ttitle"><b>${esc(t.title)}</b><span class="meta">${esc(t.folder || "")}${t.folder ? '<span class="sep"></span>' : ""}${t.blocks} blocks · ~${Math.round(t.words / 70)} min at 70 wpm</span></div>
    <div class="tbar" title="${t.done}/${t.blocks} blocks typed at least once"><i style="width:${pctOf(t)}%"></i></div>
    <div class="tnum">${t.rounds ? `<b>${t.rounds}×</b> complete` + (t.ahead ? ` · ${Math.round(100 * t.ahead / t.blocks)}%` : "") : `${pctOf(t)}%`}</div>
    <div class="meta tlast">${last}${wpm ? ` · ${wpm} wpm` : ""}</div>
  </a>`;
}
if (!T.length) {
  $("#tlist").innerHTML = `<div class="empty">No typing texts yet. A video gets one as <code>typing/&lt;label&gt;.txt</code> next to its <code>explainer-video/</code> folder.</div>`;
} else {
  const done = T.reduce((n, t) => n + t.done, 0), blocks = T.reduce((n, t) => n + t.blocks, 0);
  $("#tsum").textContent = `${T.length} text${T.length === 1 ? "" : "s"} · ${done}/${blocks} blocks typed`;
  const recent = T.filter(t => t.last_at).sort((a, b) => b.last_at - a.last_at)[0];
  if (recent) $("#tcontinue").innerHTML = `<div class="panel tcont"><span class="meta">Continue where you stopped</span>${row(recent)}</div>`;
  const topics = [...new Set(T.map(t => t.topic))].sort(nat);
  $("#tlist").innerHTML = topics.map(tp => {
    const ts = T.filter(t => t.topic === tp).sort((a, b) => nat(a.folder + "/" + a.label, b.folder + "/" + b.label));
    return `<section class="tgroup"><h3>${avatar(tp)}<span>${esc(tp)}</span><span class="meta">${ts.length} text${ts.length > 1 ? "s" : ""}</span></h3>${ts.map(row).join("")}</section>`;
  }).join("");
}
"""

STATS = r"""
<main class="narrow">
  <div class="bar"><h2>📊 Stats</h2><span class="meta" id="since"></span></div>
  <div class="tiles" id="tiles"></div>
  <section class="chartbox">
    <div class="chead"><h3>Minutes per day, last 30 days</h3>
      <div class="legend"><span><i class="sw s1"></i>Watching</span><span><i class="sw s2"></i>Typing</span></div></div>
    <div class="chart" id="daychart"></div>
  </section>
  <section class="chartbox">
    <div class="chead"><h3>Typing speed per session (wpm)</h3><span class="meta" id="wpmnote"></span></div>
    <div class="chart" id="wpmchart"></div>
  </section>
  <section class="chartbox"><div class="chead"><h3>Per topic</h3></div><div id="pertopic"></div></section>
  <section class="chartbox"><div class="chead"><h3>Activity</h3></div><div id="timeline"></div></section>
  <div class="tip" id="tip" hidden></div>
</main>"""

STATS_JS = r"""
const D = DATA, DAY = 86400;
const dayKey = t => { const d = new Date(t * 1000); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
const mins = s => s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round(s % 3600 / 60)} min` : `${Math.round(s / 60)} min`;
const wpm = s => s.secs ? Math.round((s.chars - s.wrong) / 5 / (s.secs / 60)) : 0;
const acc = s => s.keys ? Math.round(100 * (s.keys - s.errors) / s.keys) : 0;
const now = Date.now() / 1000, today = dayKey(now);
const S = D.sessions, W = D.watch;

// ---------- tiles ----------
const inLast = (t, d) => t >= now - d * DAY;
const watchSecs = d => W.filter(w => !d || inLast(w.last, d)).reduce((n, w) => n + w.secs, 0);
const typeSecs = d => S.filter(s => !d || inLast(s.at, d)).reduce((n, s) => n + s.secs, 0);
const avgWpm = (from, to) => { const ss = S.filter(s => s.at >= now - from * DAY && s.at < now - to * DAY);
  const c = ss.reduce((n, s) => n + s.chars - s.wrong, 0), t = ss.reduce((n, s) => n + s.secs, 0); return t ? Math.round(c / 5 / (t / 60)) : null; };
const active = new Set([...W.map(w => w.day), ...S.map(s => dayKey(s.at))]);
let streak = 0; for (let t = now; active.has(dayKey(t)) || (streak === 0 && dayKey(t) === today); t -= DAY) { if (active.has(dayKey(t))) streak++; else break; }
const seen = D.videos.filter(v => v.watched).length;
const w7 = avgWpm(7, 0), w14 = avgWpm(14, 7);
const tile = (label, value, sub) => `<div class="tile"><div class="meta">${label}</div><b>${value}</b><div class="meta">${sub}</div></div>`;
$("#tiles").innerHTML =
  tile("Watched, last 7 days", mins(watchSecs(7)), `${mins(watchSecs(0))} in total`) +
  tile("Videos marked watched", `${seen}/${D.videos.length}`, `${Math.round(100 * seen / Math.max(D.videos.length, 1))}%`) +
  tile("Typed, last 7 days", mins(typeSecs(7)), `${mins(typeSecs(0))} in total`) +
  tile("Blocks typed", S.reduce((n, s) => n + s.blocks, 0), `${D.texts.reduce((n, t) => n + t.done, 0)}/${D.texts.reduce((n, t) => n + t.blocks, 0)} distinct`) +
  tile("Typing speed, last 7 days", w7 ? `${w7} wpm` : "–", w14 && w7 ? `${w7 >= w14 ? "▲" : "▼"} ${Math.abs(w7 - w14)} vs the week before` : "no earlier week") +
  tile("Streak", `${streak} day${streak === 1 ? "" : "s"}`, "in a row with watching or typing");
$("#since").textContent = D.watch_since ? `watch time is counted since ${new Date(D.watch_since * 1000).toLocaleDateString(undefined)}` : "watch time is counted from now on";

// ---------- tooltip ----------
const tip = $("#tip");
function showTip(e, html) { tip.innerHTML = html; tip.hidden = false;
  const r = tip.getBoundingClientRect(); let x = e.clientX + 14, y = e.clientY + 14;
  if (x + r.width > innerWidth - 8) x = e.clientX - r.width - 14; if (y + r.height > innerHeight - 8) y = e.clientY - r.height - 14;
  tip.style.left = x + "px"; tip.style.top = y + "px"; }
const hideTip = () => { tip.hidden = true; };
const niceMax = v => { if (v <= 0) return 10; const p = 10 ** Math.floor(Math.log10(v)), m = v / p; return (m <= 2 ? 2 : m <= 5 ? 5 : 10) * p; };
const nTicks = max => { const r = max / 10 ** Math.floor(Math.log10(max)); return r === 2 ? 4 : 5; };
const tickLabel = v => Number.isInteger(v) ? v : v.toFixed(1);
function gridLines(max, y, L, R) { let g = ""; const n = nTicks(max);
  for (let i = 0; i <= n; i++) { const v = max * i / n; g += `<line class="grid" x1="${L}" x2="${R}" y1="${y(v)}" y2="${y(v)}"/><text class="ax" x="${L - 6}" y="${y(v) + 4}" text-anchor="end">${tickLabel(v)}</text>`; }
  return g; }

// ---------- minutes per day (stacked) ----------
(() => {
  const days = []; for (let i = 29; i >= 0; i--) days.push(dayKey(now - i * DAY));
  const wm = Object.fromEntries(days.map(d => [d, 0])), tm = Object.fromEntries(days.map(d => [d, 0]));
  W.forEach(w => { if (w.day in wm) wm[w.day] += w.secs / 60; });
  S.forEach(s => { const d = dayKey(s.at); if (d in tm) tm[d] += s.secs / 60; });
  const W_ = 900, H = 220, L = 36, B = 22, T = 8, pw = W_ - L - 4, ph = H - B - T;
  const max = niceMax(Math.max(...days.map(d => wm[d] + tm[d]), 1)), y = v => T + ph - v / max * ph, bw = pw / days.length;
  let svg = `<svg viewBox="0 0 ${W_} ${H}" role="img" aria-label="Minutes watched and typed per day">`;
  svg += gridLines(max, y, L, W_ - 4);
  days.forEach((d, i) => {
    const x = L + i * bw + 3, w = Math.max(bw - 6, 2), a = wm[d], b = tm[d];
    const ha = a / max * ph, hb = b / max * ph, gap = a > 0 && b > 0 ? 2 : 0;
    if (a > 0) svg += `<path class="s1f" d="${bar(x, y(0), w, ha, b > 0 ? 0 : 4)}"/>`;
    if (b > 0) svg += `<path class="s2f" d="${bar(x, y(0) - ha - gap, w, Math.max(hb - 0, 1), 4)}"/>`;
    if (i % 5 === 4 || i === 0) svg += `<text class="ax" x="${x + w / 2}" y="${H - 6}" text-anchor="middle">${d.slice(8)}/${d.slice(5, 7)}</text>`;
    svg += `<rect class="hit" x="${L + i * bw}" y="${T}" width="${bw}" height="${ph}" data-d="${d}"/>`;
  });
  svg += `<line class="base" x1="${L}" x2="${W_ - 4}" y1="${y(0)}" y2="${y(0)}"/></svg>`;
  const el = $("#daychart"); el.innerHTML = svg;
  el.onmousemove = e => { const r = e.target.closest(".hit"); if (!r) return hideTip(); const d = r.dataset.d;
    showTip(e, `<b>${new Date(d + "T12:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })}</b>
      <div><i class="sw s1"></i>Watching ${Math.round(wm[d])} min</div><div><i class="sw s2"></i>Typing ${Math.round(tm[d])} min</div>`); };
  el.onmouseleave = hideTip;
})();
function bar(x, base, w, h, r) { // bar with a rounded top (r), standing on the baseline
  if (h <= 0) return ""; r = Math.min(r, h, w / 2);
  return `M${x},${base} V${base - h + r} Q${x},${base - h} ${x + r},${base - h} H${x + w - r} Q${x + w},${base - h} ${x + w},${base - h + r} V${base} Z`;
}

// ---------- wpm per session ----------
(() => {
  const ss = S.filter(s => s.secs >= 20).slice(-60);
  const el = $("#wpmchart");
  if (ss.length < 2) { el.innerHTML = `<div class="empty">${ss.length ? "One session so far" : "No typing sessions yet"}: the line appears after two sessions.</div>`; return; }
  $("#wpmnote").textContent = `last ${ss.length} sessions of at least 20 s`;
  const W_ = 900, H = 220, L = 36, B = 22, T = 10, pw = W_ - L - 14, ph = H - B - T;
  const vals = ss.map(wpm), max = niceMax(Math.max(...vals) * 1.1), x = i => L + 6 + i * pw / (ss.length - 1), y = v => T + ph - v / max * ph;
  let svg = `<svg viewBox="0 0 ${W_} ${H}" role="img" aria-label="Typing speed per session">`;
  svg += gridLines(max, y, L, W_ - 4);
  svg += `<polyline class="s1l" points="${vals.map((v, i) => `${x(i)},${y(v)}`).join(" ")}"/>`;
  vals.forEach((v, i) => { svg += `<circle class="s1d" cx="${x(i)}" cy="${y(v)}" r="4"/><rect class="hit" x="${x(i) - pw / ss.length / 2}" y="${T}" width="${pw / ss.length}" height="${ph}" data-i="${i}"/>`; });
  const fi = 0, li = ss.length - 1;
  svg += `<text class="ax" x="${x(fi)}" y="${H - 6}" text-anchor="start">${new Date(ss[fi].at * 1000).toLocaleDateString(undefined)}</text>`;
  svg += `<text class="ax" x="${x(li)}" y="${H - 6}" text-anchor="end">${new Date(ss[li].at * 1000).toLocaleDateString(undefined)}</text>`;
  svg += `<text class="lbl" x="${x(li) - 8}" y="${y(vals[li]) - 10}" text-anchor="end">${vals[li]} wpm</text>`;
  svg += `<line class="base" x1="${L}" x2="${W_ - 4}" y1="${y(0)}" y2="${y(0)}"/><line class="cross" id="cross" y1="${T}" y2="${T + ph}" x1="-10" x2="-10"/></svg>`;
  el.innerHTML = svg;
  el.onmousemove = e => { const r = e.target.closest(".hit"); if (!r) { $("#cross").setAttribute("x1", -10); $("#cross").setAttribute("x2", -10); return hideTip(); }
    const s = ss[+r.dataset.i]; $("#cross").setAttribute("x1", x(+r.dataset.i)); $("#cross").setAttribute("x2", x(+r.dataset.i));
    showTip(e, `<b>${wpm(s)} wpm</b> · ${acc(s)}% acc<div>${esc(s.title)}</div><div class="meta">${new Date(s.at * 1000).toLocaleString(undefined, { dateStyle: "short", timeStyle: "short" })} · ${s.blocks} block${s.blocks > 1 ? "s" : ""} · ${mins(s.secs)}</div>`); };
  el.onmouseleave = () => { hideTip(); $("#cross").setAttribute("x1", -10); $("#cross").setAttribute("x2", -10); };
})();

// ---------- per topic ----------
(() => {
  const topics = [...new Set(D.videos.map(v => v.topic))].sort(nat);
  const rows = topics.map(tp => {
    const vs = D.videos.filter(v => v.topic === tp), ids = new Set(vs.map(v => v.id));
    const ws = W.filter(w => ids.has(w.video)).reduce((n, w) => n + w.secs, 0);
    const ts = D.texts.filter(t => t.topic === tp), ss = S.filter(s => s.topic === tp);
    const tsec = ss.reduce((n, s) => n + s.secs, 0), c = ss.reduce((n, s) => n + s.chars - s.wrong, 0);
    return `<tr><td>${avatar(tp)} ${esc(tp)}</td><td>${vs.filter(v => v.watched).length}/${vs.length}</td><td>${ws ? mins(ws) : "–"}</td>
      <td>${ts.length ? `${ts.reduce((n, t) => n + t.done, 0)}/${ts.reduce((n, t) => n + t.blocks, 0)}` : "–"}</td><td>${tsec ? mins(tsec) : "–"}</td>
      <td>${tsec ? Math.round(c / 5 / (tsec / 60)) : "–"}</td></tr>`;
  }).join("");
  $("#pertopic").innerHTML = `<table class="stable"><tr><th>Topic</th><th>Videos watched</th><th>Watch time</th><th>Blocks typed</th><th>Typing time</th><th>wpm</th></tr>${rows}</table>`;
})();

// ---------- activity ----------
(() => {
  const ev = [];
  W.forEach(w => ev.push({ t: w.last, html: `📺 Watched <a href="/watch/${w.video}">${esc(w.title)}</a> <span class="meta">${mins(w.secs)}</span>` }));
  D.videos.filter(v => v.watched).forEach(v => ev.push({ t: v.watched, html: `✓ Marked <a href="/watch/${v.id}">${esc(v.title)}</a> as watched` }));
  S.forEach(s => ev.push({ t: s.at, html: `⌨ Typed ${s.blocks} block${s.blocks > 1 ? "s" : ""} of <a href="/type/${s.video}">${esc(s.title)}</a> <span class="meta">${wpm(s)} wpm · ${acc(s)}% · ${mins(s.secs)}</span>` }));
  ev.sort((a, b) => b.t - a.t);
  let lastDay = "";
  $("#timeline").innerHTML = ev.length ? ev.slice(0, 80).map(e => { const d = dayKey(e.t), head = d !== lastDay; lastDay = d;
    return (head ? `<div class="tday">${new Date(e.t * 1000).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}</div>` : "") +
      `<div class="tev"><span class="meta">${new Date(e.t * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}</span><span>${e.html}</span></div>`; }).join("")
    : `<div class="empty">Nothing yet.</div>`;
})();
"""

WATCH = r"""
<div class="watch">
  <div>
    <div class="player"><iframe id="frame" allow="autoplay; fullscreen"></iframe></div>
    <h1 id="title"></h1>
    <div class="owner">
      <span id="av"></span><div class="who"><b id="topic"></b><span class="meta" id="folder"></span></div>
      <button class="pill" id="watched"></button>
      <a class="pill" id="typebtn" hidden title="Type the summary of this lesson">⌨ Type</a>
      <button class="pill primary" id="next" hidden>Next →</button>
      <button class="pill" id="reveal" title="Show the file in its folder">📁 Show in folder</button>
      <a class="pill" id="standalone" target="_blank" title="Open the player on its own">↗ Open alone</a>
    </div>
    <div class="desc"><div class="meta" id="stats"></div><p id="subtitle"></p></div>
    <div class="transcript" id="transcript"><div class="bar"><h2>Transcript</h2></div></div>
  </div>
  <aside>
    <div class="panel"><h4>Chapters <span id="chapcount"></span></h4><div class="chapters" id="chapters"></div></div>
    <div id="more"></div>
  </aside>
</div>"""

WATCH_JS = r"""
const v = DATA.videos.find(x => x.id === DATA.id), S = DATA.scenes;
const params = new URLSearchParams(location.search);
const q = params.get("q") || "";
const frame = $("#frame");
document.title = v.title;
store.set("evlib:opened:" + v.id, String(Date.now()));
$("#q").value = q;
$("#title").textContent = v.title;
$("#av").outerHTML = avatar(v.topic);
$("#topic").innerHTML = `<a href="/?topic=${encodeURIComponent(v.topic)}">${esc(v.topic)}</a>`;
$("#folder").innerHTML = v.folder ? `<a href="/?topic=${encodeURIComponent(v.topic)}&folder=${encodeURIComponent(v.folder.split("/")[0])}">${esc(v.folder)}</a>` : "";
$("#stats").innerHTML = `${fmt(v.duration)} at 1×<span class="sep"></span>${v.chapters} chapters` +
  (v.quizzes ? `<span class="sep"></span>${v.quizzes} pause question${v.quizzes === 1 ? "" : "s"}` : "") + `<span class="sep"></span>${ago(v.mtime)}` +
  (v.lang ? `<span class="sep"></span>${esc(v.lang.toUpperCase())}` : "");
$("#subtitle").textContent = v.subtitle || "";
$("#standalone").href = `/video/${v.id}`;
if (v.typing) { const b = $("#typebtn"); b.hidden = false; b.href = `/type/${v.id}`; b.textContent = typeLabel(v); }
$("#reveal").onclick = () => fetch(`/api/reveal/${v.id}`, { method: "POST", headers: { "X-Explainer-Video": "1" } });
$("#chapcount").textContent = `${S.length}`;
function showWatched() {
  const on = progress(v) >= 1;
  $("#watched").classList.toggle("done", on);
  $("#watched").textContent = on ? "✓ Watched" : "✓ Mark as watched";
  $("#watched").title = on ? "Click to mark as unwatched" : "";
}
$("#watched").onclick = async () => { await setWatched(v, progress(v) < 1); showWatched(); };
showWatched();

const hl = s => { let h = esc(s); if (!q) return h;
  for (const w of q.split(/\s+/).filter(Boolean)) h = h.replace(new RegExp(`(${w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\w*)`, "gi"), "<mark>$1</mark>");
  return h; };
$("#chapters").innerHTML = S.map((s, i) => `<div class="chap" data-s="${i}"><span class="num">${i + 1}</span>
  <div>${esc(s.heading || v.title)}${s.chapter ? `<small>${esc(s.chapter)}</small>` : ""}</div><time>${fmt(s.start)}</time></div>`).join("");
$("#transcript").insertAdjacentHTML("beforeend", S.map((s, i) => `<section id="t${i + 1}"><h3 data-s="${i}"><time>${fmt(s.start)}</time>${i + 1}. ${esc(s.heading || v.title)}</h3>
  <p>${hl(s.text)}</p></section>`).join(""));

function go(si, play = true) {
  frame.contentWindow.postMessage({ evGoto: si, play }, location.origin);
  frame.focus();
  scrollTo({ top: 0, behavior: "smooth" });
}
$("#chapters").onclick = e => { const c = e.target.closest("[data-s]"); if (c) go(+c.dataset.s); };
$("#transcript").onclick = e => { const c = e.target.closest("h3[data-s]"); if (c) go(+c.dataset.s); };

// list on the side: first the same folder (ordered by file name), then the rest of the topic
const same = DATA.videos.filter(x => x.topic === v.topic);
const series = same.filter(x => x.folder === v.folder).sort((a, b) => nat(a.path, b.path));
const rest = same.filter(x => x.folder !== v.folder).sort((a, b) => b.mtime - a.mtime);
const next = series[series.indexOf(v) + 1];
if (next) { $("#next").hidden = false; $("#next").title = next.title; $("#next").onclick = () => location.href = `/watch/${next.id}`; }
const mini = x => `<a class="mini ${x.id === v.id ? "now" : ""}" href="/watch/${x.id}">${thumb(x)}<div><h3 title="${esc(x.title)}">${esc(x.title)}</h3>
  <div class="meta">${where(x)}</div><div class="meta">${x.chapters} chapters<span class="sep"></span>${ago(x.mtime)}</div></div></a>`;
$("#more").innerHTML = (series.length > 1 ? `<div class="panel"><h4>${esc(v.folder || v.topic)} <span>${series.indexOf(v) + 1} / ${series.length}</span></h4><div style="padding:8px">${series.map(mini).join("")}</div></div>` : "") +
  (rest.length ? `<div class="bar"><h2 style="font-size:16px">More from ${esc(v.topic)}</h2></div>${rest.map(mini).join("")}` : "");

// follow the position of the player
addEventListener("message", e => {
  if (e.origin !== location.origin || e.source !== frame.contentWindow || e.data?.evPos == null) return;
  document.querySelectorAll(".chap.on").forEach(c => c.classList.remove("on"));
  const c = document.querySelector(`.chap[data-s="${e.data.si}"]`);
  if (c) { c.classList.add("on"); const box = $("#chapters"); if (c.offsetTop < box.scrollTop || c.offsetTop > box.scrollTop + box.clientHeight - 40) box.scrollTop = c.offsetTop - 60; }
  if (e.data.evPos >= e.data.beats - 1 && !v.watched) setWatched(v, true).then(showWatched); // watched to the end
  if (e.data.evPos >= e.data.beats - 1 && !e.data.playing && next) $("#next").textContent = "Next: " + next.title.slice(0, 40) + (next.title.length > 40 ? "…" : "") + " →";
});
const start = parseInt(params.get("s") || "0", 10);
frame.addEventListener("load", () => { if (start > 0) go(start - 1, false); frame.focus(); }, { once: true });
frame.src = `/video/${v.id}`;
"""

# ---------- main ----------

class Server(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets a second process bind the same port; bind exclusively, so a second start notices that the
    # library is already running.
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True

    def server_bind(self):
        if sys.platform == "win32":
            import socket
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main() -> None:
    need()
    utf8_output()
    ap = argparse.ArgumentParser(description="Local library of explainer videos")
    ap.add_argument("--root", action="append", default=[], help="folder to search (remembered; may be repeated)")
    ap.add_argument("--remove-root", action="append", default=[], help="stop searching this folder")
    ap.add_argument("--list-roots", action="store_true")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--open", action="store_true", help="open the library in the browser")
    ap.add_argument("--autostart", choices=["on", "off"], help="Windows: start hidden at logon")
    args = ap.parse_args()

    if args.autostart:
        return autostart(args.autostart == "on", args.port)
    con = connect()
    roots = get_roots(con)
    if args.root or args.remove_root:
        roots = [canon(r) for r in roots + args.root]
        roots = [r for r in roots if r not in {canon(x) for x in args.remove_root}]
        set_roots(con, roots)
    if args.list_roots or not roots:
        print("Folders:", *(roots or ["(none: add one with --root <folder>)"]), sep="\n  ")
        if args.list_roots:
            return

    url = f"http://127.0.0.1:{args.port}/"
    try:
        httpd = Server(("127.0.0.1", args.port), Handler)
    except OSError:  # already running (e.g. through autostart)
        print(f"The library, or another program, already uses {url}")
        if args.open:
            webbrowser.open(url)
        return
    print("Looking for videos...", file=sys.stderr)
    r = scan(con, verbose=True, force=True)
    con.close()
    print(f"{r['videos']} video(s), {r['indexed']} new or changed.  Library: {url}   (Ctrl+C to stop)")
    if args.open:
        threading.Timer(0.3, webbrowser.open, (url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
