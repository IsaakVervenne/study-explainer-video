"""Extract the text of a pdf (paper or slides) with page markers, to read the source fully and quickly.

Usage:
    python extract_text.py <pdf> <output.txt>

Every page starts with "===== PAGE n =====". For slides one page is one slide, so page n is slide n.
"""
from __future__ import annotations

import sys
from pathlib import Path

from _common import need, open_pdf, utf8_output


def main() -> None:
    need("pypdfium2")
    utf8_output()
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    pdf, out = Path(sys.argv[1]), Path(sys.argv[2])
    doc = open_pdf(pdf)
    chars = 0
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for i, page in enumerate(doc, 1):
            text = page.get_textpage().get_text_bounded().replace("\r\n", "\n")
            chars += len(text.strip())
            f.write(f"\n\n===== PAGE {i} =====\n{text}")
    w, h = doc[0].get_size()
    print(f"{out}: {len(doc)} pages of {w:.0f}x{h:.0f} pt, {out.stat().st_size // 1000} kB")
    if chars < 20 * len(doc):
        print("Almost no text found: this is probably a scan or a set of images. Look at the pages with pdf_pages.py instead.")


if __name__ == "__main__":
    main()
