"""Render the report pages shown on the site (``make paper``): site/report/page-N.jpg."""

import re
from pathlib import Path

import pypdfium2 as pdfium

ROOT = Path(__file__).resolve().parents[2]
WIDTH = 720  # matches the width/height attributes in site/index.html

pages = sorted(
    {int(n) for n in re.findall(r"report/page-(\d+)\.jpg", (ROOT / "site/index.html").read_text())}
)
pdf = pdfium.PdfDocument(ROOT / "paper" / "report.pdf")
for n in pages:
    page = pdf[n - 1]
    image = page.render(scale=2 * WIDTH / page.get_width()).to_pil().convert("RGB")
    size = (WIDTH, round(WIDTH * page.get_height() / page.get_width()))
    image.resize(size).save(ROOT / "site" / "report" / f"page-{n}.jpg", quality=82, optimize=True)
print(f"{len(pdf)} pages; previews: {pages}")
