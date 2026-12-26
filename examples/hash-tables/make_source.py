"""Make source.pdf, the two-page document that the example video explains.

It counts probes in real hash tables (fixed random seed, so the numbers are always the same), writes a page around them and
prints that to pdf with headless Chrome, Edge or Chromium. Standard library only.

Usage: python examples/hash-tables/make_source.py
"""
import random
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parents[1] / "skills" / "explainer-video"
KATEX = (SKILL / "assets" / "vendor" / "katex").as_uri()  # its fonts are free to embed, unlike most system fonts
sys.path.insert(0, str(SKILL / "scripts"))
from screenshots import find_browser  # noqa: E402

SLOTS, TABLES, SEED = 10_007, 40, 2026
LOADS = (0.50, 0.60, 0.70, 0.80, 0.90, 0.95)


def measure(load: float, rng: random.Random) -> tuple[float, float]:
    """Average probes for a key that is present and for one that is absent, over TABLES tables with linear probing."""
    hit = miss = 0.0
    n = round(SLOTS * load)
    for _ in range(TABLES):
        used = [False] * SLOTS
        probes = 0
        for _ in range(n):
            i = rng.randrange(SLOTS)
            probes += 1
            while used[i]:
                i = (i + 1) % SLOTS
                probes += 1
            used[i] = True
        hit += probes / n  # finding a key takes the same steps as inserting it did
        run = total = 0  # an absent key walks to the end of the run it lands in
        first_free = used.index(False)
        for k in range(SLOTS):  # backwards from a free slot, so every run is seen from its end
            run = run + 1 if used[(first_free - k) % SLOTS] else 0
            total += run + 1
        miss += total / SLOTS
    return hit / TABLES, miss / TABLES


def theory(a: float) -> tuple[float, float]:
    return (1 + 1 / (1 - a)) / 2, (1 + 1 / (1 - a) ** 2) / 2


def chart(rows: list[tuple]) -> str:
    left, top, w, h, ymax = 60, 20, 560, 250, 30

    def x(a: float) -> float:
        return left + (a - 0.4) / 0.6 * w

    def y(v: float) -> float:
        return top + h - min(v, ymax) / ymax * h

    grid = "".join(f'<line x1="{left}" x2="{left + w}" y1="{y(v)}" y2="{y(v)}" stroke="#ddd"/>'
                   f'<text x="{left - 8}" y="{y(v) + 4}" text-anchor="end">{v}</text>' for v in range(0, ymax + 1, 10))
    ticks = "".join(f'<text x="{x(a / 10)}" y="{top + h + 20}" text-anchor="middle">{a * 10}%</text>' for a in range(4, 11))
    lines = ""
    for which, color in ((1, "#c0392b"), (0, "#2c5fb3")):
        pts = [(a / 200, theory(a / 200)[which]) for a in range(80, 200)]
        lines += f'<polyline fill="none" stroke="{color}" stroke-width="2" points="' + " ".join(
            f"{x(a):.1f},{y(v):.1f}" for a, v in pts if v <= ymax) + '"/>'
        lines += "".join(f'<circle cx="{x(r[0]):.1f}" cy="{y(r[1 + which]):.1f}" r="4" fill="{color}"/>'
                         for r in rows if r[1 + which] <= ymax)
    return (f'<svg viewBox="0 0 640 320" width="640">{grid}{ticks}{lines}'
            f'<text x="{x(.70)}" y="{y(14)}" fill="#c0392b" text-anchor="middle">key is absent</text>'
            f'<text x="{x(.90)}" y="{y(17)}" fill="#2c5fb3" text-anchor="middle">key is present</text>'
            f'<text x="{left + w / 2}" y="{top + h + 42}" text-anchor="middle">how full the table is</text>'
            f'<text x="14" y="{top + h / 2}" transform="rotate(-90 14 {top + h / 2})" text-anchor="middle">slots looked at</text></svg>')


def document() -> str:
    rng = random.Random(SEED)
    rows = [(a, *measure(a, rng)) for a in LOADS]
    table = "".join(f"<tr><td>{a:.0%}</td><td>{h:.2f}</td><td>{theory(a)[0]:.2f}</td><td>{m:.1f}</td><td>{theory(a)[1]:.1f}</td></tr>"
                    for a, h, m in rows)
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>How full can a hash table get?</title>
<link rel="stylesheet" href="{KATEX}/katex.min.css"><script src="{KATEX}/katex.min.js"></script>
<style>@page {{ size: A4; margin: 22mm 20mm }} body {{ font: 12pt/1.45 KaTeX_Main; color: #111 }} .katex {{ font-size: 1em }}
h1 {{ font-size: 21pt; margin: 0 0 4pt }} h2 {{ font-size: 14pt; margin: 16pt 0 4pt }} .by {{ color: #555 }}
table {{ border-collapse: collapse; margin: 10pt auto; width: 100% }} td, th {{ padding: 5pt 10pt; text-align: center }}
thead tr:last-child, table {{ border-bottom: 1.5px solid #111 }} table {{ border-top: 1.5px solid #111 }}
.f {{ text-align: center; font-size: 13pt; margin: 10pt }} figure {{ margin: 10pt 0; text-align: center }}
figcaption, caption {{ font-size: 10pt; color: #333; caption-side: bottom; padding-top: 5pt }} svg text {{ font: 14px KaTeX_Main }}
.page2 {{ break-before: page }}</style>
<h1>How full can a hash table get?</h1><p class="by">A small measurement of linear probing. Example document of the explainer-video project.</p>
<h2>1. The question</h2>
<p>A hash table turns a key into a slot number and stores the key there. If the slot is taken, <b>linear probing</b> simply tries the
next slot, and the next, until one is free. Looking a key up follows the same path. It stops at the key, or at the first free
slot, which proves that the key is absent.</p>
<p>A fuller table wastes less memory, but its keys clump together into long runs. How full can it get before lookups become slow?</p>
<h2>2. Method</h2>
<p>We filled tables of {SLOTS:,} slots with random keys to a chosen <i>load</i> <span class="m">\\alpha</span>, the share of slots in use. For every load we
built {TABLES} tables and counted how many slots a lookup inspects, once for every key that is present and once from every
possible starting slot for a key that is absent. We compare this with the classic analysis by Knuth, for large tables:</p>
<p class="f"><span class="m">\\text{{present: }}\\tfrac12\\Bigl(1+\\tfrac1{{1-\\alpha}}\\Bigr)\\qquad \\text{{absent: }}\\tfrac12\\Bigl(1+\\tfrac1{{(1-\\alpha)^2}}\\Bigr)</span></p>
<h2>3. Results</h2>
<table><caption><b>Table 1.</b> Average number of slots inspected per lookup.</caption>
<thead><tr><th></th><th colspan="2">key is present</th><th colspan="2">key is absent</th></tr>
<tr><th>load</th><th>measured</th><th>formula</th><th>measured</th><th>formula</th></tr></thead><tbody>{table}</tbody></table>
<div class="page2"></div>
<figure>{chart(rows)}<figcaption><b>Figure 1.</b> Slots inspected against load. Lines: the formulas. Dots: our measurements.</figcaption></figure>
<p>Keys that are present stay cheap for a long time. Keys that are absent get expensive much earlier, because such a lookup
always walks to the end of a run.</p>
<h2>4. What to do with it</h2>
<p>Resize the table before it gets too full. Doubling at a load of about 70% keeps a failed lookup near six slots. Waiting until 90%
makes it about eight times as expensive, to save a fifth of the memory.</p>
<h2>5. Limits</h2>
<p>The keys were random, so the hash was ideal. Real keys with a weak hash function clump more. We counted slots and not time:
neighbouring slots are often in the same cache line, which makes linear probing faster in practice than the counts suggest.</p>
<script>for (const e of document.querySelectorAll(".m")) katex.render(e.textContent, e)</script></html>"""


def main() -> None:
    browser = find_browser() or sys.exit("This needs Chrome, Edge or Chromium.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        page = Path(d) / "source.html"
        page.write_text(document(), encoding="utf-8")
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--user-data-dir={d}/profile",
                        f"--print-to-pdf={HERE / 'source.pdf'}", page.as_uri()], check=True, capture_output=True, timeout=60)
    print(HERE / "source.pdf")


if __name__ == "__main__":
    main()
