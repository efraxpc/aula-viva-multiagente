"""Testes da interface Streamlit (AppTest, modo dummy, offline)."""
import os
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def abrir():
    os.environ["AULA_VIVA_LLM"] = "dummy"
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    return at


def test_app_carrega_com_abas_e_status():
    at = abrir()
    assert [t.label for t in at.tabs][:5] == ["💬 Assistente", "📝 Corretor ENEM", "📚 Copiloto do professor",
                                             "🛒 Pedro Escolar", "🔎 Bastidores"]
    assert any("Modo local" in m.value for m in at.sidebar.markdown)


def test_chat_roteia_para_copiloto():
    at = abrir()
    at.chat_input(key="pedido").set_value(
        "Crie um plano de aula de matemática para o 6º ano sobre frações equivalentes").run()
    assert not at.exception, at.exception
    resp = [m for m in at.chat_message if m.name == "assistant"]
    assert resp and "EF06MA" in resp[-1].markdown[-1].value
    assert "Copiloto" in str(resp[-1].markdown[0].value)


def test_corretor_gera_notas_e_hitl_retoma():
    at = abrir()
    at.button(key="corr-go").click().run()
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "av-notas" in html and "C5" in html                     # cards C1..C5
    aprovar = at.button(key="corr-aprovar")                       # interrupt real -> controles HITL
    assert aprovar is not None
    aprovar.click().run()
    assert not at.exception, at.exception
    assert at.session_state.corr["correcao"]["revisado_por_professor"] is True
    assert not at.session_state.pend.get("corr")


def test_pedro_escolar_pede_aprovacao_da_coordenacao():
    at = abrir()
    at.button[[b.label for b in at.button].index("Cotar")].click().run()
    assert not at.exception, at.exception
    assert at.session_state.pend["pedro"]["valor"]["tipo"] == "aprovacao_compra"
    at.button(key="pedro-aprovar").click().run()
    assert at.session_state.compra["status"] == "aprovada_coordenacao"


def test_copiloto_folha_de_exercicios_e_exportacao():
    at = abrir()
    at.button[[b.label for b in at.button].index("Gerar plano de aula")].click().run()
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "av-num" in html and "av-bncc" in html and "av-nivel" in html and "av-tl" in html
    assert "av-dua" in html                                        # toggle DUA ligado (turma com TEA)
    assert any(e.label == "Ver gabarito" for e in at.expander)
    p = at.session_state.plano["plano"]
    from aula_viva.folha import gerar_docx
    aluno, prof = gerar_docx(p, professor=False), gerar_docx(p, professor=True)
    assert aluno[:2] == b"PK" and len(prof) > len(aluno) > 5000
    from docx import Document
    import io
    txt_a = "\n".join(c.text for t in Document(io.BytesIO(aluno)).tables for c in t._cells)
    txt_p = "\n".join(c.text for t in Document(io.BytesIO(prof)).tables for c in t._cells)
    assert "Gabarito" not in txt_a and "Gabarito" in txt_p
