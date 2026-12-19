"""Gera o PDF do relatório (nome exigido pelo enunciado) a partir de docs/RELATORIO.md via Edge headless.

    uv run --with markdown python scripts/gerar_pdf.py
"""
import pathlib
import re
import subprocess

import markdown

RAIZ = pathlib.Path(__file__).resolve().parent.parent
DOCS = RAIZ / "docs"
SAIDA = DOCS / "efrain_colmenares_ai-agents_langgraph-multiagent.pdf"
EDGE = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]

md = (DOCS / "RELATORIO.md").read_text(encoding="utf-8")
# python-markdown exige linha em branco antes de listas/tabelas
linhas, out = md.splitlines(), []
for i, l in enumerate(linhas):
    if i and (l.startswith("|") or re.match(r"^\s*[-*] ", l)) and linhas[i - 1].strip() and not (
            linhas[i - 1].startswith("|") or re.match(r"^\s*[-*] ", linhas[i - 1])):
        out.append("")
    out.append(l)
html = markdown.markdown("\n".join(out), extensions=["tables", "fenced_code", "sane_lists"])
html = html.replace('src="figuras/', f'src="{(DOCS / "figuras").as_uri()}/')
html = html.replace('src="evidencias/', f'src="{(DOCS / "evidencias").as_uri()}/')
css = """
@page { size: A4; margin: 16mm 14mm; }
body { font-family: 'Segoe UI', Inter, Arial, sans-serif; font-size: 10pt; line-height: 1.42; color: #1d2330; }
h1 { color: #1f4e79; font-size: 20pt; border-bottom: 3px solid #e07b39; padding-bottom: 4px; }
h2 { color: #1f4e79; font-size: 14pt; margin-top: 18px; border-bottom: 1px solid #d6dde8; page-break-after: avoid; }
h3 { color: #2b5d8a; font-size: 11.5pt; page-break-after: avoid; }
table { border-collapse: collapse; width: 100%; font-size: 8.6pt; margin: 6px 0 10px; page-break-inside: avoid; }
th { background: #e8eef6; } th, td { border: 1px solid #c9d3e0; padding: 3px 5px; vertical-align: top; }
img { max-width: 100%; max-height: 225mm; width: auto; height: auto; display: block; margin: 8px auto 2px; page-break-inside: avoid; }
p:has(> img) { page-break-inside: avoid; }
img[src*="f4_router"] { max-width: 55%; }   /* figura estreita: sem isso ocupa meia página */
p:has(> em:first-child) { font-size: 9pt; color: #33404a; margin-top: 2px; }
code { background: #f2f4f7; padding: 0 2px; font-size: 8.6pt; }
pre { background: #f2f4f7; padding: 6px 8px; font-size: 8pt; white-space: pre-wrap; page-break-inside: avoid; }
strong { color: #13243a; }
hr { border: 0; border-top: 1px solid #d6dde8; }
"""
pagina = f"<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'><style>{css}</style></head><body>{html}</body></html>"
tmp = DOCS / "_relatorio.html"
tmp.write_text(pagina, encoding="utf-8")
edge = next(p for p in EDGE if pathlib.Path(p).exists())
subprocess.run([edge, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--virtual-time-budget=8000",
                f"--print-to-pdf={SAIDA}", tmp.as_uri()], check=True, timeout=180)
print("PDF:", SAIDA, SAIDA.stat().st_size, "bytes")
