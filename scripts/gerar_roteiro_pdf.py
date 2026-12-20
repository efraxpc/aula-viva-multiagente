"""Gera docs/ROTEIRO_FALAS.pdf a partir de docs/ROTEIRO_FALAS.md (Edge headless, mesmo visual do PDF anterior).

    uv run --with markdown python scripts/gerar_roteiro_pdf.py
"""
import pathlib
import subprocess

import markdown

RAIZ = pathlib.Path(__file__).resolve().parent.parent
DOCS = RAIZ / "docs"
SAIDA = DOCS / "ROTEIRO_FALAS.pdf"
EDGE = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]

md = (DOCS / "ROTEIRO_FALAS.md").read_text(encoding="utf-8")
html = markdown.markdown(md, extensions=["tables", "fenced_code", "sane_lists", "nl2br"])
css = """
@page { size: A4; margin: 16mm 16mm 14mm 16mm; }
body { font-family: Arial, Helvetica, sans-serif; font-size: 10pt; line-height: 1.5; color: #111; }
h1 { font-size: 18pt; margin: 0 0 5mm; }
h2 { font-size: 12pt; margin: 5mm 0 2mm; padding-top: 3mm; border-top: 1px solid #ccc; page-break-after: avoid; }
h3 { font-size: 11pt; margin: 4mm 0 2mm; }
p { margin: 0 0 2mm; }
blockquote { margin: 2mm 0 3mm; padding: 2.5mm 4mm; background: #f2f4ff; border-left: 4px solid #4a5bd4; page-break-inside: avoid; }
blockquote p { margin: 0; }
code { font-family: Consolas, 'Liberation Mono', monospace; font-size: 8.8pt; background: #eee; padding: 0 2px; border-radius: 2px; }
hr { border: 0; border-top: 1px solid #ccc; margin: 4mm 0; }
li { margin-bottom: 1mm; }
"""
pagina = (f"<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'><title>Roteiro com falas — Aula Viva</title>"
          f"<style>{css}</style></head><body>{html}</body></html>")
tmp = DOCS / "_roteiro_falas.html"
tmp.write_text(pagina, encoding="utf-8")
edge = next(p for p in EDGE if pathlib.Path(p).exists())
subprocess.run([edge, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={SAIDA}",
                tmp.as_uri()], check=True, timeout=120)
tmp.unlink()
print("PDF:", SAIDA, SAIDA.stat().st_size, "bytes")
