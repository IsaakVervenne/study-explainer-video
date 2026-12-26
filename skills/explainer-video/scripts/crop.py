"""Cut a part of a pdf page (slide, figure, table) out as a png, for example as an image in a summary.

Usage:
    python crop.py <pdf> <page> <output.png> [x0 y0 x1 y1] [--dpi 150]

The clip is in fractions of the page, as in the script json; without it you get the whole page.
Choose the clip with pdf_pages.py.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from _common import get_page, need, open_pdf, render, utf8_output


def main() -> None:
    need("pypdfium2", "PIL")
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pdf", type=Path)
    ap.add_argument("page", type=int)
    ap.add_argument("out", type=Path)
    ap.add_argument("clip", nargs="*", type=float)
    ap.add_argument("--dpi", type=int, default=150)
    a = ap.parse_args()
    if len(a.clip) not in (0, 4):
        ap.error("a clip needs four numbers: x0 y0 x1 y1")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    render(get_page(open_pdf(a.pdf), a.page, a.pdf), a.dpi, a.clip or (0, 0, 1, 1)).save(a.out)
    print(a.out)


if __name__ == "__main__":
    main()
