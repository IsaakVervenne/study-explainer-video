"""Keep the typing progress after a typing text was edited.

Usage:
    python typing_remap.py <text.txt> [--old <old version.txt> | --git <ref>] [--apply]

The library knows a block by the hash of its typed text. After an edit it is a new block, and the counts ("typed 2x") and
"continue where you stopped" point to a hash that no longer exists. This script matches the blocks of the old and the new
version by title (the first line; equal titles in order) and moves the typing log and the position to the new hashes. The
sessions themselves (speed, time) do not change.

Without --old it takes the version from git (HEAD by default), so: edit the text, run this, and only then commit.
Without --apply it only shows what it would do. With --apply it makes a backup of the database first.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

import library  # its typing_blocks and DB, so the hashes are exactly the same
from _common import need, utf8_output


def blocks_of(raw: str) -> list[dict]:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "old.txt"
        p.write_text(raw, encoding="utf-8")
        return library.typing_blocks(p)


def keyed(blocks: list[dict]) -> dict[tuple[str, int], str]:
    """(title, how many times that title came before) -> hash."""
    seen, out = {}, {}
    for b in blocks:
        n = seen.get(b["title"], 0)
        seen[b["title"]] = n + 1
        out[(b["title"], n)] = b["h"]
    return out


def old_version(txt: Path, old: Path | None, ref: str) -> str:
    if old:
        return old.read_text(encoding="utf-8")
    r = subprocess.run(["git", "-C", str(txt.parent), "show", f"{ref}:./{txt.name}"], capture_output=True, check=False)
    if r.returncode:
        sys.exit(f"No old version in git ({ref}): {r.stderr.decode(errors='replace').strip()}\nGive one with --old <file>.")
    return r.stdout.decode("utf-8")


def main() -> None:
    need()
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("text", type=Path, help="the edited typing text (.txt)")
    ap.add_argument("--old", type=Path, help="the old version as a file")
    ap.add_argument("--git", default="HEAD", help="git ref of the old version when --old is missing (default HEAD)")
    ap.add_argument("--apply", action="store_true", help="really change the database")
    a = ap.parse_args()
    txt = a.text.resolve()
    if not txt.is_file():
        sys.exit(f"No such file: {txt}")

    old, new = keyed(blocks_of(old_version(txt, a.old, a.git))), keyed(library.typing_blocks(txt))
    title = {h: k[0] for k, h in old.items()}
    remap = {h: new[k] for k, h in old.items() if k in new and new[k] != h}
    gone = {h for k, h in old.items() if k not in new}

    with closing(library.connect()) as con:
        same = os.path.normcase(library.canon(txt))
        texts = [t for (t,) in con.execute("SELECT text FROM typing_log UNION SELECT text FROM typing_pos")
                 if os.path.normcase(library.canon(t)) == same]
        if not texts:
            print(f"{txt.name}: nothing typed yet, so there is nothing to move.")
            return
        q = ",".join("?" * len(texts))
        rows = con.execute(f"SELECT id, block FROM typing_log WHERE text IN ({q})", texts).fetchall()
        pos = con.execute(f"SELECT text, block FROM typing_pos WHERE text IN ({q})", texts).fetchall()
        moves = [(remap[b], i) for i, b in rows if b in remap]
        pos_moves = [(remap[b], t) for t, b in pos if b in remap]

        for h in remap:
            if n := sum(b == h for _, b in rows):
                print(f"  {title[h][:60]:<62}{n} time(s) typed")
        for _, b in pos:
            if b in remap:
                print(f"  position (continue where you stopped): {title[b][:60]}")
        for t in sorted({title[b] for _, b in rows if b in gone}):
            print(f"  ! not in the new version (title changed or removed), its history stays unlinked: {t}")
        print(f"{txt.name}: {len(moves)} log row(s) and {len(pos_moves)} position(s) to move"
              + ("" if a.apply else "  (nothing changed yet: add --apply)"))
        if not a.apply or not (moves or pos_moves):
            return
        backup = library.DB.with_name(library.DB.name + time.strftime(".bak-%Y%m%d-%H%M%S"))
        with closing(sqlite3.connect(backup)) as b:
            con.backup(b)
        with con:
            con.executemany("UPDATE typing_log SET block = ? WHERE id = ?", moves)
            con.executemany("UPDATE typing_pos SET block = ? WHERE text = ?", pos_moves)
        print(f"Done. Backup: {backup}")


if __name__ == "__main__":
    main()
