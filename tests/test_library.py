import http.client
import json
import re
import threading
from urllib.parse import quote

import library
import pytest

POST = {"X-Explainer-Video": "1"}


@pytest.fixture(scope="module")
def video(lesson):
    """The built example with a project profile above it and a typing text next to it."""
    (lesson.parent / "explainer-video-profile.md").write_text("# test", encoding="utf-8")
    typing = lesson / "typing"
    typing.mkdir()
    (typing / "en.txt").write_text("Probing\ntry the next slot\n| 6.1 slots\n\nCost\nit grows fast\n", encoding="utf-8")
    (typing / "en.figs.json").write_text(json.dumps({"blocks": {"Cost": [
        {"src": "../explainer-video/build/check.png", "caption": "a figure"}, {"src": "../../../outside.png"}]}}), encoding="utf-8")
    from PIL import Image
    Image.new("RGB", (4, 4)).save(lesson / "explainer-video" / "build" / "check.png")
    Image.new("RGB", (4, 4)).save(lesson.parent.parent / "outside.png")
    return lesson / "explainer-video" / "explainer_en.html"


@pytest.fixture(scope="module")
def ask(video):
    server = library.Server(("127.0.0.1", 0), library.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def request(path, method="GET", body=None, **headers):
        con = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        con.request(method, path, body=json.dumps(body) if body is not None else None,
                    headers={k.replace("_", "-"): v for k, v in headers.items()})
        r = con.getresponse()
        out = (r.status, r.read(), dict(r.getheaders()))
        con.close()
        return out

    yield request
    server.shutdown()
    server.server_close()


@pytest.fixture(scope="module")
def vid(ask, video):
    """The number of the video in the library, found by opening it by path."""
    status, _, headers = ask("/open?path=" + quote(str(video)))
    assert status == 302
    return re.fullmatch(r"/watch/(\d+)", headers["Location"])[1]


def test_pages(ask, vid):
    status, body, _ = ask("/")
    assert status == 200 and b"How full can a hash table get?" in body
    for path in (f"/watch/{vid}", "/type", "/stats", f"/type/{vid}", f"/thumb/{vid}"):
        assert ask(path)[0] == 200, path
    assert ask("/nothing")[0] == 404
    assert ask("/watch/999")[0] == 302


def test_topic_is_the_folder_with_the_project_profile(vid, lesson):
    con = library.connect()
    assert con.execute("SELECT topic, folder FROM videos WHERE id = ?", (vid,)).fetchone() == (lesson.parent.name, "lesson 4")
    con.close()


def test_light_video_and_its_assets(ask, vid, video):
    status, body, headers = ask(f"/video/{vid}")
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    assert status == 200 and b"base64" not in body.split(b"const DATA = ")[1].split(b"\n")[0]
    asset = re.search(rb'"/asset/[0-9a-f]{40}\.mp3"', body)[0].decode().strip('"')
    status, whole, headers = ask(asset)
    assert status == 200 and headers["Content-Type"] == "audio/mpeg"
    status, part, headers = ask(asset, Range="bytes=10-19")
    assert (status, part, headers["Content-Range"]) == (206, whole[10:20], f"bytes 10-19/{len(whole)}")
    assert ask("/asset/../library.sqlite")[0] == 404


def test_search_in_what_is_said(ask, vid):
    hits = json.loads(ask("/api/search?q=free+slo")[1])
    assert any(str(h["video"]) == vid for h in hits)
    assert json.loads(ask('/api/search?q="')[1]) == []


def test_watched_and_watch_time(ask, vid):
    assert ask(f"/api/watched/{vid}", "POST", {"watched": True}, **POST)[0] == 200
    assert ask(f"/api/watchlog/{vid}", "POST", {"secs": 9999}, **POST)[0] == 200
    con = library.connect()
    assert con.execute("SELECT watched IS NOT NULL FROM videos WHERE id = ?", (vid,)).fetchone()[0]
    assert con.execute("SELECT sum(secs) FROM watch_log").fetchone()[0] == 120  # at most two minutes per message
    con.close()


def test_other_websites_are_refused(ask, vid, video):
    assert ask("/", Host="evil.example")[0] == 403  # DNS rebinding
    assert ask("/", Host="127.0.0.1.evil.example:8787")[0] == 403
    assert ask("/open?path=" + quote(str(video)), Sec_Fetch_Site="cross-site")[0] == 403
    assert ask(f"/api/watched/{vid}", "POST", {"watched": False})[0] == 403  # without our own header
    assert ask(f"/api/watched/{vid}", "POST", {"watched": False}, Sec_Fetch_Site="cross-site", **POST)[0] == 403
    assert ask("/", Sec_Fetch_Site="none")[0] == 200


def test_a_link_on_another_website_works_only_when_clicked(ask, video):
    path = "/open?path=" + quote(str(video))
    page = {"Sec_Fetch_Site": "cross-site", "Sec_Fetch_Mode": "navigate", "Sec_Fetch_Dest": "document"}
    assert ask(path, **page)[0] == 403  # a script or a redirect sent you there
    assert ask(path, Sec_Fetch_User="?1", **page)[0] == 302
    assert ask(path, Sec_Fetch_User="?1", **{**page, "Sec_Fetch_Dest": "iframe"})[0] == 403
    assert ask(path, Sec_Fetch_User="?1", Host="evil.example", **page)[0] == 403


@pytest.mark.parametrize("path", [r"\\server\share\explainer_en.html", "//server/share/explainer_en.html", "/etc/passwd", ""])
def test_open_takes_only_local_videos(ask, path):
    assert ask("/open?path=" + quote(path))[0] == 404


@pytest.mark.parametrize(("path", "ok"), [
    ("C:\\Users\\me\\explainer_en.html", True), ("d:/lessons/explainer_en.html", True),
    ("\\\\server\\share", False), ("//server/share", False),
    ("\\??\\UNC\\server\\share", False), ("\\\\?\\UNC\\server\\share", False), ("explainer_en.html", False),
])
def test_windows_paths_need_a_drive(path, ok):
    assert library.local_path(path, windows=True) is ok


def test_too_large_a_message_is_refused(ask, vid):
    assert ask(f"/api/watched/{vid}", "POST", {"x": "y" * 70_000}, **POST)[0] == 413


def test_typing(ask, vid, video):
    text = video.parent.parent / "typing" / "en.txt"
    blocks = library.typing_blocks(text)
    assert [b["title"] for b in blocks] == ["Probing", "Cost"]
    assert blocks[0]["calc"] == ["6.1 slots"] and "6.1" not in blocks[0]["text"]
    figs, per = library.typing_figs(text, blocks)
    assert [f["caption"] for f in figs] == ["a figure"] and list(per) == [blocks[1]["h"]]  # not the one outside the folder
    assert ask(f"/tfig/{vid}/0")[0] == 200 and ask(f"/tfig/{vid}/1")[0] == 404
    entry = {"block": blocks[0]["h"], "next": blocks[1]["h"], "session": "s", "secs": 10, "chars": 24, "keys": 25}
    assert ask(f"/api/type/{vid}", "POST", entry, **POST)[0] == 200
    con = library.connect()
    assert library.typing_summary(con, str(video)) == {"blocks": 2, "done": 1, "rounds": 0, "ahead": 1}
    con.close()


def test_typing_progress_survives_an_edit(ask, vid, video, tmp_path):
    from conftest import run
    text = library.typing_text(library.canon(video))
    old = tmp_path / "old.txt"
    old.write_text(text.read_text(encoding="utf-8"), encoding="utf-8")
    entry = {"block": library.typing_blocks(text)[1]["h"], "session": "t", "secs": 10, "chars": 24, "keys": 25}
    assert ask(f"/api/type/{vid}", "POST", entry, **POST)[0] == 200
    text.write_text(old.read_text(encoding="utf-8").replace("grows fast", "grows very fast"), encoding="utf-8")

    def done():
        con = library.connect()
        blocks, counts = library.typing_blocks(text), library.typing_counts(con, text)
        con.close()
        return counts.get(blocks[1]["h"], 0)

    r = run("typing_remap.py", text, "--old", old)
    assert "1 log row(s)" in r.stdout and done() == 0, r.stderr
    r = run("typing_remap.py", text, "--old", old, "--apply")
    assert "Backup" in r.stdout and done() == 1, r.stderr


def test_a_removed_video_disappears(tmp_path, video):
    copy = tmp_path / "explainer-video" / "explainer_en.html"
    copy.parent.mkdir()
    copy.write_bytes(video.read_bytes())
    library.register(copy)
    con = library.connect()
    count = "SELECT count(*) FROM videos WHERE path = ?"
    library.scan(con, force=True)
    assert con.execute(count, (library.canon(copy),)).fetchone()[0] == 1
    copy.unlink()
    library.scan(con, force=True)
    assert con.execute(count, (library.canon(copy),)).fetchone()[0] == 0
    con.close()
