#!/usr/bin/env python3
"""../fig/*.svg → fig/*.pdf (矢量)。只转正文 \\includegraphics 用到的图, SVG 没变就跳过。用 Chrome 打印, 字体与 ../build.py 一致。"""
import os
import re
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHROME = os.environ.get("CHROME", str(Path.home() / ".cache/ms-playwright/chromium-1223/chrome-linux64/chrome"))
FONTS = Path(os.environ.get("FONT_DIR", "/mnt/c/Windows/Fonts")).as_uri()
FACES = "".join(f'@font-face{{font-family:{n};src:url("{FONTS}/{f}");{x}}}' for n, f, x in (
    ("RSong", "simsun.ttc", ""), ("RHei", "simhei.ttf", "font-weight:100 900"), ("RKai", "simkai.ttf", ""),
    ("RTimes", "times.ttf", ""), ("RTimes", "timesbd.ttf", "font-weight:bold"), ("RTimes", "timesi.ttf", "font-style:italic"),
    ("RMono", "consola.ttf", "")))

tex = "".join(p.read_text(encoding="utf-8") for p in (HERE / "sections").glob("*.tex"))
(HERE / "fig").mkdir(exist_ok=True)
for name in sorted(set(re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{fig/([^}]+)\.pdf\}", tex))):
    src, dst = HERE.parent / f"fig/{name}.svg", HERE / f"fig/{name}.pdf"
    if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
        continue
    svg = src.read_text(encoding="utf-8")
    w, h = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg).groups()
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "p.html"
        page.write_text(f'<!doctype html><meta charset="utf-8"><style>{FACES}@page{{size:{w}px {h}px;margin:0}}'
                        f"body{{margin:0}}svg{{display:block;width:{w}px!important;height:{h}px!important}}</style>{svg}", encoding="utf-8")
        subprocess.run([CHROME, "--headless", "--no-sandbox", "--allow-file-access-from-files", "--no-pdf-header-footer",
                        "--virtual-time-budget=10000", f"--print-to-pdf={dst}", page.as_uri()],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    print(f"{name}.svg → {name}.pdf")
