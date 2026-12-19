"""Folha de exercícios do plano (R14 — saída estruturada → documento): DOCX do aluno e do professor.

Usa só python-docx a partir do `PlanoDeAula` (dict) produzido pelo Copiloto.
"""
from __future__ import annotations

import io

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor, Cm

from .dados import bncc_por_codigo

LETRAS = "ABCDEFGH"
VERDE = RGBColor(0x23, 0x42, 0x3A)
CINZA = RGBColor(0x55, 0x64, 0x5B)
COR_NIVEL = {"fácil": "2F6B4F", "médio": "C98A12", "desafio": "B8453A"}


def rotulo_ano(ano) -> str:
    """'06', '6', '6º ano' → '6º ano' (o LLM às vezes já devolve o texto completo)."""
    import re
    m = re.search(r"\d+", str(ano or ""))
    return f"{int(m.group())}º ano" if m else str(ano or "")


def descricao_bncc(codigo: str) -> str:
    h = bncc_por_codigo().get(codigo)
    return h["texto"] if h else "Código não encontrado na BNCC"


def _sombrear(cell, hex_cor: str) -> None:
    tc = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear"), shd.set(qn("w:color"), "auto"), shd.set(qn("w:fill"), hex_cor)
    tc.append(shd)


def _run(par, texto, bold=False, size=None, cor=None, italic=False):
    r = par.add_run(str(texto or "").replace("**", "").replace("__", ""))
    r.bold, r.italic = bold, italic
    if size:
        r.font.size = Pt(size)
    if cor:
        r.font.color.rgb = cor
    return r


def gerar_docx(plano: dict, professor: bool = False) -> bytes:
    """Folha do aluno (sem gabarito) ou versão do professor (gabarito, BNCC, DUA, sequência didática)."""
    doc = Document()
    sec = doc.sections[0]
    sec.top_margin = sec.bottom_margin = Cm(1.8)
    sec.left_margin = sec.right_margin = Cm(2)
    estilo = doc.styles["Normal"]
    estilo.font.name, estilo.font.size = "Calibri", Pt(11)

    # cabeçalho da escola (placeholder) + identificação
    cab = doc.add_table(rows=1, cols=2)
    cab.alignment = WD_TABLE_ALIGNMENT.CENTER
    esq, dir_ = cab.rows[0].cells
    _sombrear(esq, "23423A"), _sombrear(dir_, "23423A")
    p = esq.paragraphs[0]
    _run(p, "[NOME DA ESCOLA]\n", bold=True, size=13, cor=RGBColor(0xFF, 0xFD, 0xF5))
    _run(p, f"{plano.get('componente', '')} · {rotulo_ano(plano.get('ano'))} · {plano.get('duracao_min', 50)} min",
         size=10, cor=RGBColor(0xD9, 0xE4, 0xDC))
    p = dir_.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _run(p, "VERSÃO DO PROFESSOR" if professor else "FOLHA DO ALUNO", bold=True, size=11,
         cor=RGBColor(0xF2, 0xB6, 0x32))

    doc.add_paragraph()
    if not professor:
        ident = doc.add_paragraph()
        _run(ident, "Nome: ______________________________________   Turma: ________   Data: ____/____/______")
    t = doc.add_paragraph()
    _run(t, plano.get("titulo", "Folha de exercícios"), bold=True, size=16, cor=VERDE)

    if professor:
        h = doc.add_paragraph()
        _run(h, "Habilidades BNCC", bold=True, cor=VERDE)
        for c in plano.get("habilidades", []):
            par = doc.add_paragraph(style="List Bullet")
            _run(par, f"{c} — ", bold=True), _run(par, descricao_bncc(c), size=10, cor=CINZA)
        if plano.get("etapas"):
            h = doc.add_paragraph()
            _run(h, "Sequência didática", bold=True, cor=VERDE)
            for e in plano["etapas"]:
                doc.add_paragraph(e, style="List Number")

    h = doc.add_paragraph()
    _run(h, "Exercícios", bold=True, size=13, cor=VERDE)
    for e in plano.get("exercicios", []):
        tab = doc.add_table(rows=1, cols=1)
        tab.style = "Table Grid"
        tr_pr = tab.rows[0]._tr.get_or_add_trPr()
        tr_pr.append(OxmlElement("w:cantSplit"))  # exercício nunca quebra entre páginas
        cel = tab.rows[0].cells[0]
        _sombrear(cel, "FBFAF4")
        cab_ex = cel.paragraphs[0]
        _run(cab_ex, f"{e.get('numero', '')}. ", bold=True, size=13, cor=VERDE)
        meta = f"{e.get('tipo', '').capitalize()} · {e.get('tempo_min', '')} min"
        if professor:
            meta = f"{e.get('habilidade', '')} · {e.get('nivel', '')}" + (f" ({e['bloom']})" if e.get("bloom") else "") + f" · {meta}"
        _run(cab_ex, meta, size=9, cor=RGBColor.from_string(COR_NIVEL.get(e.get("nivel"), "55645B")) if professor else CINZA)
        _run(cel.add_paragraph(), e.get("enunciado", ""))
        for i, a in enumerate(e.get("alternativas") or []):
            par = cel.add_paragraph()
            par.paragraph_format.left_indent = Cm(0.6)
            _run(par, f"(   ) {LETRAS[i]}) ", bold=True), _run(par, a)
        if not professor and e.get("tipo") != "múltipla escolha":
            for _ in range(3):
                _run(cel.add_paragraph(), "_" * 86, cor=RGBColor(0xB9, 0xC7, 0xBC))
        if professor:
            g = cel.add_paragraph()
            _run(g, "Gabarito: ", bold=True, cor=RGBColor(0x2F, 0x6B, 0x4F)), _run(g, e.get("gabarito", "—"))
            if e.get("versao_dua"):
                d = cel.add_paragraph()
                _run(d, "Versão adaptada (DUA): ", bold=True, cor=RGBColor(0x8A, 0x5A, 0x35))
                _run(d, e["versao_dua"], italic=True)
                if e.get("apoio_visual"):
                    _run(d, f"  [apoio visual: {e['apoio_visual']}]", size=9, cor=CINZA)
        doc.add_paragraph()

    if professor and plano.get("adaptacoes_dua"):
        h = doc.add_paragraph()
        _run(h, "Adaptações DUA da turma", bold=True, cor=VERDE)
        for a in plano["adaptacoes_dua"]:
            _run(doc.add_paragraph(style="List Bullet"), a)
    rod = doc.add_paragraph()
    _run(rod, "Gerado pelo Aula Viva (Copiloto do professor) — revise antes de aplicar.", size=8, cor=CINZA, italic=True)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
