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
html = html.replace('src="diagramas/', f'src="{(DOCS / "diagramas").as_uri()}/')
# capa no formato do relatório anterior: seções 1–4 na 1ª página; seção 5 e evidências começam em página nova
html = html.replace('<p><em>Figura', '<p class="legenda"><em>Figura')
html = re.sub(r'<h2>(5|9)\. ', lambda m: f'<h2 class="quebra">{m.group(1)}. ', html)
css = """
/* mesmo visual do relatório do bloco LangChain (ReportLab): Liberation Sans/Arial, preto, texto justificado */
@page { size: A4; margin: 22mm 22mm 20mm 22mm; }
body { font-family: 'Liberation Sans', Arial, Helvetica, sans-serif; font-size: 11pt; line-height: 1.75; color: #000; }
h1 { font-size: 20pt; font-weight: normal; text-align: center; margin: 2mm 0 8mm; }
h2 + p strong:only-child { font-style: italic; }
h2 + p:not(.legenda) { }
h2 { font-size: 16pt; font-weight: normal; margin: 9mm 0 3mm; page-break-after: avoid; }
h2.quebra { page-break-before: always; margin-top: 0; }
h3 { font-size: 11.5pt; font-weight: bold; margin: 6mm 0 2mm; page-break-after: avoid; }
h4 { font-size: 10.5pt; font-weight: bold; margin: 4mm 0 1mm 6mm; page-break-after: avoid; }
p { text-align: justify; text-indent: 8mm; margin: 0 0 2.2mm; }
h2 + p { text-indent: 8mm; }
ol, ul { margin: 1mm 0 3mm 6mm; } li { text-align: justify; margin-bottom: 1mm; }
table { border-collapse: collapse; width: 100%; font-size: 8.8pt; line-height: 1.3; margin: 3mm 0 4mm; }
tr { page-break-inside: avoid; } thead { display: table-header-group; }
th { background: #e6e6e6; font-weight: bold; text-align: left; }
th, td { border: 0.6pt solid #b0b0b0; padding: 3px 5px; vertical-align: top; }
img { max-width: 100%; max-height: 215mm; width: auto; height: auto; display: block; margin: 4mm auto 1mm; page-break-inside: avoid; }
p:has(> img) { page-break-inside: avoid; text-indent: 0; }
img[src*="f4_router"] { max-width: 55%; }   /* figura estreita: sem isso ocupa meia página */
p.legenda { font-size: 9pt; text-indent: 0; text-align: left; margin: 0 4mm 5mm; }
code { font-family: 'Liberation Mono', Consolas, monospace; font-size: 8.8pt; }
td, th { overflow-wrap: anywhere; } td code { word-break: break-word; }
html, body { max-width: 100%; overflow-wrap: anywhere; }
pre { font-family: 'Liberation Mono', Consolas, monospace; font-size: 7.8pt; line-height: 1.35; white-space: pre-wrap; margin: 2mm 0 4mm; page-break-inside: avoid; }
pre code { font-size: 7.8pt; }
"""
pagina = f"<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'><style>{css}</style></head><body>{html}</body></html>"
tmp = DOCS / "_relatorio.html"
tmp.write_text(pagina, encoding="utf-8")
edge = next(p for p in EDGE if pathlib.Path(p).exists())
subprocess.run([edge, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--virtual-time-budget=8000",
                f"--print-to-pdf={SAIDA}", tmp.as_uri()], check=True, timeout=180)
print("PDF:", SAIDA, SAIDA.stat().st_size, "bytes")
