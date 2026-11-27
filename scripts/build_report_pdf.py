"""Render docs/report/report.md to a Letter PDF (needs the markdown and playwright packages):
    python scripts/build_report_pdf.py docs/report/report.md docs/report/report.pdf"""
import markdown, sys, pathlib, asyncio
from playwright.async_api import async_playwright
src = pathlib.Path(sys.argv[1]); out = pathlib.Path(sys.argv[2])
md = src.read_text(encoding="utf-8")
body = markdown.markdown(md, extensions=["tables"])
body = body.replace("<h2>References</h2>", '<h2 class="refs">References</h2>')
css = """
@page { size: Letter; margin: 0.6in 0.65in; }
body { font-family: 'Liberation Serif', 'Times New Roman', serif; font-size: 10.2pt; line-height: 1.28; color: #000; }
h1 { font-size: 15.5pt; margin: 0 0 2pt; color: #000; }
h1 + p { margin-top: 0; color: #000; font-size: 9.6pt; }
h2 { font-size: 11.5pt; margin: 9pt 0 3pt; color: #000; }
p { margin: 0 0 5pt; text-align: justify; }
ul, ol { margin: 0 0 5pt 0; padding-left: 16pt; } li { margin-bottom: 2pt; }
table { border-collapse: collapse; width: 100%; font-size: 8.6pt; margin: 4pt 0 6pt; font-family: 'Liberation Sans', Arial, sans-serif; }
th { background: #fff; color: #000; text-align: left; padding: 2.5pt 4pt; border-top: 1pt solid #000; border-bottom: 1pt solid #000; }
td { border-bottom: 0.5pt solid #ccc; padding: 2.5pt 4pt; }
tr:last-child td { border-bottom: 1pt solid #000; }
code { font-family: 'Liberation Mono', 'Courier New', monospace; font-size: 8.8pt; }
img { width: 100%; margin: 2pt 0 4pt; }
h2 { break-after: avoid; } table, img { break-inside: avoid; }
"""
html = f"<!doctype html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{body}</body></html>"
(out.with_suffix(".html")).write_text(html, encoding="utf-8")
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(); pg = await b.new_page()
        await pg.goto(out.with_suffix(".html").resolve().as_uri()); await pg.wait_for_load_state("networkidle")
        await pg.pdf(path=str(out), format="Letter", print_background=True, prefer_css_page_size=True)
        await b.close()
asyncio.run(main())
