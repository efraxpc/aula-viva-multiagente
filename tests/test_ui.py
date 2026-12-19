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


def html_msg(msg) -> str:
    return " ".join(m.value for m in msg.markdown)


def test_chat_roteia_para_copiloto():
    at = abrir()
    at.chat_input(key="pedido").set_value(
        "Crie um plano de aula de matemática para o 6º ano sobre frações equivalentes").run()
    assert not at.exception, at.exception
    resp = [m for m in at.chat_message if m.name == "assistant"]
    assert resp and "Copiloto" in str(resp[-1].markdown[0].value)
    h = html_msg(resp[-1])
    assert "av-plano-chat" in h and "EF06MA" in h and "av-exs" in h     # cabeçalho + resumo dos exercícios
    assert "Habilidades BNCC:" not in h                                 # não é mais o texto corrido
    abrir_btn = at.button(key="chat-abrir-1")
    abrir_btn.click().run()
    assert not at.exception, at.exception
    assert at.session_state.abas == "📚 Copiloto do professor"
    assert at.session_state.plano["plano"]["titulo"]                   # plano levado para a aba Copiloto


def test_chat_corretor_componentes_e_nao_texto():
    at = abrir()
    at.button(key="sug-Corrigir redação").click().run()
    assert not at.exception, at.exception
    m = at.session_state.chat[-1]
    assert m["estruturado"]["agente"] == "corretor" and m["estruturado"]["correcao"]["notas"]
    resp = [c for c in at.chat_message if c.name == "assistant"][-1]
    h = html_msg(resp)
    assert "av-gauge" in h and "av-notas" in h and "av-ck" in h          # total /1000, chips C1–C5, checklist
    assert "Nota proposta:" not in h and "Auditoria:" not in h          # o texto cru não aparece
    assert "Sem revisão do(a) professor(a)" in h or "Revisado por professor(a)" in h
    rot = [e.label for e in resp.expander]
    assert sum(r.startswith(("C1 ·", "C2 ·", "C3 ·", "C4 ·", "C5 ·")) for r in rot) == 5
    assert any("apoio de IA" in c.value for c in resp.caption)          # aviso como legenda com ícone


def test_chat_pedro_oferta_e_aprovacao():
    at = abrir()
    at.button(key="sug-Cotar kit de robótica").click().run()
    assert not at.exception, at.exception
    at.button(key="chat-aprovar").click().run()                         # > R$ 2.000: coordenação aprova no chat
    assert not at.exception, at.exception
    assert at.session_state.chat[-1]["estruturado"]["agente"] == "pedro_escolar"
    h = html_msg([c for c in at.chat_message if c.name == "assistant"][-1])
    assert "av-oferta" in h and "Aprovada pela coordenação" in h


def graficos(at):
    return at.get("vega_lite_chart")


def test_corretor_grafico_checklist_hitl_e_devolutiva():
    at = abrir()
    at.button(key="corr-go").click().run()
    assert not at.exception, at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "av-gauge" in html and "av-ck" in html                  # total /1000 com faixa + checklist do auditor
    assert "Aguardando o(a) professor(a)" in html                  # item HITL pendente no checklist
    assert len(graficos(at)) >= 1                                  # A × B × consenso (Altair)
    assert html.count("O que significa") >= 3                      # cada figura explica a leitura
    aprovar = at.button(key="corr-aprovar")                       # interrupt real -> controles HITL
    assert aprovar is not None
    aprovar.click().run()
    assert not at.exception, at.exception
    corr = at.session_state.corr["correcao"]
    assert corr["revisado_por_professor"] is True and corr["decisao_professor"]["quando"]
    assert not at.session_state.pend.get("corr")
    assert at.session_state.hitl_log[-1]["Decisão"] == "aprovou"
    rotulos = [e.label for e in at.expander]
    assert sum(r.startswith(("C1 ·", "C2 ·", "C3 ·", "C4 ·", "C5 ·")) for r in rotulos) == 5   # devolutiva por competência
    assert any(r.startswith("Registro de decisões humanas") for r in rotulos)
    html = " ".join(m.value for m in at.markdown)
    assert "Coerência nota × devolutiva" in html and "aprovou" in html


def test_pedro_escolar_pede_aprovacao_da_coordenacao():
    at = abrir()
    at.button[[b.label for b in at.button].index("Cotar")].click().run()
    assert not at.exception, at.exception
    assert at.session_state.pend["pedro"]["valor"]["tipo"] == "aprovacao_compra"
    at.button(key="pedro-aprovar").click().run()
    assert at.session_state.compra["status"] == "aprovada_coordenacao"
    assert len(graficos(at)) >= 1                                  # total por loja + linha de orçamento
    df = at.dataframe[-1].value
    assert {"Preço unit.", "Frete", "Total", "Situação"} <= set(df.columns)
    assert df["Total"].str.startswith("R$ ").all() and "Escolhida" in set(df["Situação"])


def test_bastidores_timeline_metricas_e_diagrama():
    at = abrir()
    at.button(key="corr-go").click().run()
    assert not at.exception, at.exception
    rot = {m.label: m.value for m in at.metric}
    assert int(rot["Nós executados"]) >= 15 and rot["Revisão humana"] == "sim"
    assert rot["Chamadas LLM"] == "0"                              # modo local: nenhuma chamada a LLM
    html = " ".join(m.value for m in at.markdown)
    assert "av-vt" in html and "Avaliador ×10" in html and "⏸" in html
    assert at.selectbox(key="bast-nivel").options[0].startswith("Nível 1")
    assert any(e.label.startswith("Kanban da rubrica") for e in at.expander)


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
