"""Render pdf pages as png with a grid, to choose cut-outs (clip) for the script json.

Usage:
    python pdf_pages.py <pdf> <output folder> [pages, e.g. 1,4-6]

The grid has a line every 5% (thicker every 10%) with labels 0..100, so you can read a clip as fractions of the page:
[x0, y0, x1, y1], for example [0.08, 0.10, 0.50, 0.42].
"""
from __future__ import annotations

import sys
from pathlib import Path

from _common import get_page, need, open_pdf, parse_ranges, render, utf8_output


def main() -> None:
    need("pypdfium2", "PIL")
    from PIL import Image, ImageDraw, ImageFont
    utf8_output()
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    pdf, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    doc = open_pdf(pdf)
    font = ImageFont.load_default(12)
    for nr in parse_ranges(sys.argv[3] if len(sys.argv) > 3 else "", len(doc)):
        img = render(get_page(doc, nr, pdf), 110).convert("RGBA")
        w, h = img.size
        grid = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(grid)
        for i in range(1, 20):
            thick = i % 2 == 0
            x, y = w * i // 20, h * i // 20
            color = (255, 0, 0, 170 if thick else 80)
            d.line((x, 0, x, h), fill=color)
            d.line((0, y, w, y), fill=color)
            if thick:
                d.text((x + 2, 1), str(i * 5), fill=(255, 0, 0, 255), font=font)
                d.text((2, y - 14), str(i * 5), fill=(255, 0, 0, 255), font=font)
        path = out / f"p{nr:02d}.png"
        Image.alpha_composite(img, grid).convert("RGB").save(path)
        print(path)


if __name__ == "__main__":
    main()
