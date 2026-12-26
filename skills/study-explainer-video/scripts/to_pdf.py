"""Convert slides (.pptx, .ppt, .odp) to pdf, so the other scripts can read them.

Usage:
    python to_pdf.py <slides.pptx> [<output.pdf>]

Tries LibreOffice first and then, on Windows, PowerPoint itself. If neither is installed: open the slides and use
"Save as > PDF".
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from _common import need, utf8_output

SOFFICE = (r"C:\Program Files\LibreOffice\program\soffice.exe", "/Applications/LibreOffice.app/Contents/MacOS/soffice")


def find_soffice() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice") or next((c for c in SOFFICE if Path(c).exists()), None)


def has_powerpoint() -> bool:
    if sys.platform != "win32":
        return False
    import winreg
    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "PowerPoint.Application"))
        return True
    except OSError:
        return False


def via_soffice(src: Path, out: Path) -> bool:
    exe = find_soffice()
    if not exe:
        return False
    with tempfile.TemporaryDirectory() as d:  # soffice picks the file name itself, so keep it away from existing files
        subprocess.run([exe, "--headless", "--convert-to", "pdf", "--outdir", d, str(src)], check=True, capture_output=True)
        made = Path(d) / f"{src.stem}.pdf"
        if made.exists():
            shutil.move(made, out)
            return True
    return False


def via_powerpoint(src: Path, out: Path) -> bool:
    if not has_powerpoint():
        return False
    # The paths go through the environment: in the command itself a quote in a file name would end the string.
    ps = ("$ErrorActionPreference = 'Stop'; $app = New-Object -ComObject PowerPoint.Application; "
          "try { $p = $app.Presentations.Open($env:EV_SRC, $true, $false, $false); $p.SaveAs($env:EV_OUT, 32); $p.Close() } "
          "finally { $app.Quit() }")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, check=False,
                       env={**os.environ, "EV_SRC": str(src), "EV_OUT": str(out)})
    return r.returncode == 0 and out.exists()


def main() -> None:
    need()
    utf8_output()
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    src = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else src.with_suffix(".pdf")
    if not src.is_file():
        sys.exit(f"No such file: {src}")
    if out.exists():
        sys.exit(f"{out} already exists. Give another output name, or remove it first.")
    out.parent.mkdir(parents=True, exist_ok=True)
    for method in (via_soffice, via_powerpoint):
        try:
            if method(src, out):
                print(out)
                return
        except (OSError, subprocess.CalledProcessError) as e:
            print(f"{method.__name__}: {e}", file=sys.stderr)
    sys.exit("Could not convert the slides: this needs LibreOffice (https://www.libreoffice.org), or PowerPoint on Windows.\n"
             "Without either: open the slides and choose 'Save as > PDF'.")


if __name__ == "__main__":
    main()
