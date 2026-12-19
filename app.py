"""Aula Viva — interface gráfica (Streamlit) para professores e coordenação.

    ./project.sh ui                    # abre em http://localhost:8501
    AULA_VIVA_LLM=dummy ./project.sh ui   # sem chave (modo local determinístico)

A interface NÃO reimplementa nada: todas as abas chamam o MESMO grafo de `aula_viva.grafo.construir_grafo`
(supervisor/roteador → Copiloto | Corretor | Pedro Escolar). O streaming usa
`grafo.stream(..., stream_mode=["updates", "custom"], subgraphs=True)` e o HITL usa `interrupt()` do grafo
com `Command(resume=...)` na MESMA thread.
"""
from __future__ import annotations

import html
import os
import uuid
from pathlib import Path

import streamlit as st
from langgraph.types import Command

from aula_viva.dados import redacoes, temas
from aula_viva.folha import descricao_bncc, gerar_docx, rotulo_ano
from langgraph.checkpoint.memory import MemorySaver

from aula_viva.grafo import construir_grafo, entrada
from aula_viva.llm import modo_llm
from aula_viva.observabilidade import configurar_langsmith
from aula_viva.pedro_escolar import ROTULOS as MOTIVOS

RAIZ = Path(__file__).resolve().parent
DOCS = RAIZ / "docs"
LANGSMITH_ON = configurar_langsmith()
TEM_CHAVE = bool(os.getenv("GOOGLE_API_KEY"))

st.set_page_config(page_title="Aula Viva · assistente do professor", page_icon="🍎", layout="wide")


# ------------------------------------------------------------------ recursos compartilhados
@st.cache_resource(show_spinner=False)
def obter_grafo():
    """Um único grafo compilado por processo; o checkpointer em memória guarda as threads da sessão."""
    return construir_grafo(MemorySaver())


ROTULOS = {
    "higienizar": "Memória (trimming)", "guardrail_entrada": "Guardrail LGPD", "roteador": "Roteador",
    "copiloto": "Copiloto", "corretor": "Corretor ENEM", "pedro_escolar": "Pedro Escolar",
    "materiais_do_plano": "Materiais do plano", "bloqueado": "Bloqueado", "responder": "Resposta",
    "planejador": "Planejador", "buscador_agente": "Busca BNCC (ReAct)", "ferramentas": "Ferramentas",
    "coletar_habilidades": "Habilidades", "gerador": "Gerador", "adaptador_dua": "Adaptação DUA",
    "revisor": "Revisor (Reflexion)", "consenso": "Consenso", "auditor": "Auditor", "hitl": "Revisão humana",
    "devolutiva": "Devolutiva", "validar_pedido": "Interpretar pedido", "coletar_itens": "Itens",
    "consultar_cep": "CEP", "comparar_ofertas": "Comparar ofertas", "consultar_politicas": "Políticas (RAG)",
    "verificar": "Verificação", "aprovacao_coordenacao": "Aprovação da coordenação",
}
AGENTES_TOPO = {"roteador", "copiloto", "corretor", "pedro_escolar", "materiais_do_plano", "bloqueado", "responder"}


def rotulo(no: str) -> str:
    base = no.split(".")[-1]
    return ROTULOS.get(base, base.replace("_", " ").capitalize())


def descrever(chunk) -> dict | None:
    """Converte um evento do stream (subgraphs=True) num passo legível da linha do tempo."""
    ns, tipo, dado = chunk
    agente = ns[0].split(":")[0] if ns else ""
    if tipo == "custom":
        if "avaliador" in dado:
            return {"agente": "corretor", "no": f"Avaliador {dado['avaliador']}",
                    "detalhe": f"nota {dado['nota']}" + (" (fallback)" if dado.get("degradado") else "")}
        if "consenso" in dado:
            return {"agente": "corretor", "no": "Consenso ponderado", "detalhe": f"{dado['consenso']}"}
        if "auditor" in dado:
            return {"agente": "corretor", "no": "Auditor", "detalhe": "; ".join(dado["auditor"]) or "sem achados"}
        if "watchdog" in dado:
            return {"agente": "corretor", "no": f"Watchdog {dado['watchdog']}", "detalhe": dado.get("evento", "")}
        return None
    for no, upd in (dado or {}).items():
        if no.startswith("__") or no == "avaliador":
            continue
        detalhe = ""
        if no == "roteador" and upd and upd.get("intencao"):
            i = upd["intencao"]
            detalhe = f"intenção {i['acao']}/{i['recurso']} → {rotulo(upd['destino'])}"
        elif no == "guardrail_entrada" and upd:
            g = upd["guardrail"]
            detalhe = "bloqueado: " + "; ".join(g["motivos"]) if g["bloqueado"] else ("; ".join(g["motivos"]) or "ok")
        elif no == "planejador" and upd:
            detalhe = f"{len(upd.get('passos') or [])} passos"
        elif no == "coletar_habilidades" and upd:
            detalhe = ", ".join(h["codigo"] for h in upd.get("habilidades", []))
        elif no == "revisor" and upd:
            detalhe = "; ".join(upd.get("criticas") or []) or "aprovado"
        elif no == "comparar_ofertas" and upd:
            detalhe = f"{len(upd.get('comparacoes') or [])} item(ns) comparado(s)"
        return {"agente": agente or no, "no": rotulo(no), "detalhe": detalhe[:160], "topo": not ns}
    return None


def trilha_agentes(passos: list[dict]) -> list[str]:
    """Roteador → Copiloto → … (agentes de topo, sem repetições seguidas)."""
    trilha: list[str] = []
    for p in passos:
        nome = rotulo(p["agente"]) if p["agente"] in AGENTES_TOPO else None
        if nome and (not trilha or trilha[-1] != nome):
            trilha.append(nome)
    return trilha


def html_timeline(passos: list[dict], ao_vivo: bool = False) -> str:
    trilha = trilha_agentes(passos)
    chips = '<span class="av-seta">→</span>'.join(f'<span class="av-chip">{html.escape(t)}</span>' for t in trilha)
    itens = "".join(
        f'<li class="{"av-topo" if p.get("topo") else "av-sub"}"><b>{html.escape(p["no"])}</b>'
        + (f' <span>{html.escape(p["detalhe"])}</span>' if p["detalhe"] else "") + "</li>"
        for p in passos[-14:])
    pulso = '<span class="av-pulso"></span>' if ao_vivo else ""
    return f'<div class="av-trilha">{pulso}{chips}</div><ul class="av-linha">{itens}</ul>'


def executar(inp, thread: str, rotulo_status: str):
    """Roda (ou retoma) o grafo com streaming e devolve (valores, interrupt_pendente, passos)."""
    grafo = obter_grafo()
    cfg = {"configurable": {"thread_id": thread}, "run_name": "aula-viva-ui"}
    passos: list[dict] = []
    with st.status(rotulo_status, expanded=True) as caixa:
        quadro = st.empty()
        base = st.session_state.ultima.get("passos", []) if isinstance(inp, Command) and \
            st.session_state.ultima.get("thread") == thread else []
        for chunk in grafo.stream(inp, cfg, stream_mode=["updates", "custom"], subgraphs=True):
            p = descrever(chunk)
            if p:
                passos.append(p)
                quadro.markdown(html_timeline(base + passos, ao_vivo=True), unsafe_allow_html=True)
        estado = grafo.get_state(cfg)
        intr = [i.value for t in estado.tasks for i in t.interrupts]
        quadro.markdown(html_timeline(base + passos), unsafe_allow_html=True)
        caixa.update(label="Aguardando sua decisão" if intr else "Concluído", state="complete", expanded=False)
    anteriores = st.session_state.ultima.get("passos", []) if isinstance(inp, Command) and \
        st.session_state.ultima.get("thread") == thread else []
    passos = anteriores + passos
    st.session_state.ultima = {"thread": thread, "passos": passos,
                               "trajetoria": estado.values.get("trajetoria", [])}
    return estado.values, (intr[0] if intr else None), passos


def thread(nome: str) -> str:
    return f"{st.session_state.sessao}-{nome}"


# ------------------------------------------------------------------ estado da sessão
def nova_conversa() -> None:
    for k in list(st.session_state.keys()):
        if k != "modo":
            del st.session_state[k]
    st.session_state.sessao = "prof-" + uuid.uuid4().hex[:6]


if "sessao" not in st.session_state:
    nova_conversa()
for k, v in {"chat": [], "pend": {}, "corr": {}, "plano": {}, "compra": {}, "ultima": {}}.items():
    st.session_state.setdefault(k, v)


# ------------------------------------------------------------------ estilo
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Caveat:wght@600;700&display=swap');
.stApp { background-image: repeating-linear-gradient(#FCFBF6 0 31px, #E6ECF3 31px 32px); }
.block-container { padding-top: 3.4rem; max-width: 1180px; }
.av-quadro { background: radial-gradient(120% 140% at 10% 0%, #2F5A4D 0%, #23423A 55%, #1C362F 100%);
  border: 10px solid #8A5A35; border-radius: 6px; padding: 18px 26px 14px; color: #F3F1E7;
  box-shadow: inset 0 0 40px rgba(0,0,0,.25); display: flex; align-items: flex-end; gap: 22px; flex-wrap: wrap; }
.av-quadro h1 { font-family: 'Caveat', cursive; font-size: 3.4rem; line-height: 1; margin: 0; color: #FFFDF5;
  padding: 0; letter-spacing: .5px; }
.av-quadro p { margin: 0 0 6px; color: #D9E4DC; font-size: 1rem; max-width: 60ch; }
.av-giz { height: 6px; width: 70px; background: #F2B632; border-radius: 3px; margin-left: auto; align-self: flex-end; }
.stTabs [data-baseweb="tab-list"] { gap: 4px; border-bottom: 2px solid #D9DFD3; }
.stTabs [data-baseweb="tab"] { background: #EEF2EA; border-radius: 10px 10px 0 0; padding: 6px 14px; }
.stTabs [aria-selected="true"] { background: #FFFFFF; border: 2px solid #D9DFD3; border-bottom-color: #FFFFFF; }
.av-trilha { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-bottom: 8px; }
.av-chip { background: #23423A; color: #FFFDF5; border-radius: 999px; padding: 3px 12px; font-weight: 700; font-size: .85rem; }
.av-seta { color: #8A5A35; font-weight: 800; }
.av-pulso { width: 10px; height: 10px; border-radius: 50%; background: #F2B632; animation: av-p 1s infinite alternate; }
@keyframes av-p { from { opacity: .3 } to { opacity: 1 } }
@media (prefers-reduced-motion: reduce) { .av-pulso { animation: none; } }
.av-linha { margin: 0; padding: 0 0 0 4px; font-size: .88rem; list-style: none; border-left: 2px dashed #B9C7BC; }
.av-linha li { margin: 3px 0; padding-left: 12px; position: relative; } .av-linha li span { color: #55645B; }
.av-linha li::before { content: ""; position: absolute; left: -6px; top: .45em; width: 10px; height: 10px;
  border-radius: 50%; background: #2F6B4F; }
.av-linha li.av-sub { margin-left: 14px; } .av-linha li.av-sub::before { left: -20px; width: 7px; height: 7px; background: #F2B632; }
.av-notas { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; margin: 6px 0 14px; }
.av-nota { background: #FFFFFF; border: 1px solid #D9DFD3; border-radius: 10px; padding: 10px 12px; }
.av-nota b { font-size: .8rem; color: #55645B; } .av-nota div.v { font-size: 1.6rem; font-weight: 800; color: #1E2A24; }
.av-barra { height: 8px; background: #EEF2EA; border-radius: 4px; overflow: hidden; }
.av-barra i { display: block; height: 100%; background: #2F6B4F; }
.av-total { font-family: 'Caveat', cursive; font-size: 3rem; color: #23423A; line-height: 1; }
.av-folha { background: #FFFFFF; border: 1px solid #D9DFD3; border-left: 4px solid #E07A6B; border-radius: 6px;
  padding: 14px 18px; white-space: pre-wrap; line-height: 1.55; }
.av-plano { background: #FFFFFF; border: 1px solid #D9DFD3; border-top: 6px solid #23423A; border-radius: 10px;
  padding: 14px 20px; margin-bottom: 12px; }
.av-plano-tit { font-family: 'Caveat', cursive; font-size: 2.3rem; color: #23423A; line-height: 1.1; }
.av-plano-meta { display: flex; flex-wrap: wrap; gap: 8px; margin: 6px 0 8px; }
.av-plano-meta span { background: #EEF2EA; border-radius: 8px; padding: 2px 10px; font-size: .88rem; color: #1E2A24; }
.av-plano-habs { font-size: .8rem; font-weight: 700; color: #55645B; display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
.av-bncc { background: #E6ECF3; color: #1F3B5A; border: 1px solid #B8C7D9; border-radius: 6px; padding: 1px 8px;
  font-family: ui-monospace, monospace; font-size: .8rem; font-weight: 700; cursor: help; }
.av-tl { list-style: none; margin: 0; padding: 0; counter-reset: tl; }
.av-tl li { counter-increment: tl; position: relative; padding: 4px 0 12px 40px; border-left: 2px solid #B9C7BC; margin-left: 13px; }
.av-tl li:last-child { border-left-color: transparent; }
.av-tl li::before { content: counter(tl); position: absolute; left: -14px; top: 0; width: 26px; height: 26px; border-radius: 50%;
  background: #23423A; color: #FFFDF5; font-weight: 800; font-size: .85rem; display: grid; place-items: center; }
div[class*="st-key-ex-"] { background: #FFFFFF; border-radius: 12px; box-shadow: 0 1px 3px rgba(30,42,36,.06); }
.av-ex-cab { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 4px; }
.av-num { width: 34px; height: 34px; border-radius: 10px; background: #23423A; color: #F2B632; font-weight: 800;
  font-size: 1.15rem; display: grid; place-items: center; }
.av-nivel { color: #FFF; border-radius: 999px; padding: 2px 10px; font-size: .78rem; font-weight: 700; }
.av-meta { color: #55645B; font-size: .82rem; } .av-tempo { margin-left: auto; font-weight: 700; }
.av-enun { font-size: 1.02rem; line-height: 1.5; margin: 6px 0; color: #1E2A24; }
.av-alts { list-style: none; padding: 0; margin: 4px 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
.av-alts li { border: 1px solid #D9DFD3; border-radius: 8px; padding: 5px 10px; background: #FBFAF4; }
.av-alts li b { display: inline-grid; place-items: center; width: 22px; height: 22px; border-radius: 50%; background: #EEF2EA;
  color: #23423A; margin-right: 6px; font-size: .8rem; }
.av-rot { font-size: .72rem; text-transform: uppercase; letter-spacing: .06em; color: #8A5A35; font-weight: 800; }
.av-dua { background: #FFF6DD; border-left: 4px solid #F2B632; border-radius: 8px; padding: 8px 12px; }
.av-dua p { font-size: 1.05rem; line-height: 1.7; margin: 4px 0; } .av-dua small { color: #55645B; }
.av-hitl { background: #FFF6DD; border: 1px solid #F2B632; border-radius: 10px; padding: 12px 16px; margin: 8px 0; }
@media (max-width: 760px) { .av-notas { grid-template-columns: repeat(2, minmax(0, 1fr)); } .av-quadro h1 { font-size: 2.6rem; } }
</style>
""", unsafe_allow_html=True)


# ------------------------------------------------------------------ barra lateral
with st.sidebar:
    st.markdown("### 🍎 Aula Viva")
    st.caption("Assistente multiagente para professores e coordenação da educação básica.")
    opcoes = ["Gemini (real)", "Local, sem chave"] if TEM_CHAVE else ["Local, sem chave"]
    padrao = 0 if modo_llm() == "gemini" and TEM_CHAVE else len(opcoes) - 1
    modo = st.radio("Modo do modelo", opcoes, index=padrao, key="modo")
    os.environ["AULA_VIVA_LLM"] = "gemini" if modo.startswith("Gemini") else "dummy"
    if modo_llm() == "gemini":
        st.badge("Agente ativo", icon=":material/smart_toy:", color="green")
    else:
        st.badge("Modo local", icon=":material/offline_bolt:", color="orange")
    st.badge("LangSmith ligado" if LANGSMITH_ON else "LangSmith desligado", icon=":material/monitoring:",
             color="green" if LANGSMITH_ON else "gray")
    st.badge("Supabase pgvector" if os.getenv("SUPABASE_DB_URL") else "Índice BNCC local",
             icon=":material/database:", color="green" if os.getenv("SUPABASE_DB_URL") else "gray")
    st.caption(f"Conversa `{st.session_state.sessao}`")
    st.button("Nova conversa", icon=":material/edit_square:", on_click=nova_conversa, width="stretch")
    st.caption("Redações, catálogo e lojas são fictícios (demonstração).")

st.markdown("""<div class="av-quadro"><h1>Aula Viva</h1>
<p>Planeje aulas alinhadas à BNCC, corrija redações no padrão ENEM com revisão humana e cote materiais
da escola — cada pedido é encaminhado ao especialista certo.</p><div class="av-giz"></div></div>""",
            unsafe_allow_html=True)
st.write("")


# ------------------------------------------------------------------ componentes reutilizados
def mostrar_notas(notas: dict, total: int, titulo: str) -> None:
    cards = "".join(f'<div class="av-nota"><b>{c}</b><div class="v">{n}</div>'
                    f'<div class="av-barra"><i style="width:{n / 2:.0f}%"></i></div></div>'
                    for c, n in sorted(notas.items()))
    st.markdown(f'<div style="display:flex;align-items:baseline;gap:14px"><span class="av-total">{total}</span>'
                f'<span>/1000 · {html.escape(titulo)}</span></div><div class="av-notas">{cards}</div>',
                unsafe_allow_html=True)


def mostrar_compra(c: dict) -> None:
    if not c:
        return
    if c.get("status") == "esclarecimento":
        st.info(c.get("mensagem", ""))
        return
    m1, m2, m3 = st.columns(3)
    m1.metric("Total do pedido", c.get("total_brl", "—"))
    orc = c.get("orcamento_centavos")
    m2.metric("Orçamento", f"R$ {orc / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") if orc else "não informado")
    situacao = {"aprovada_coordenacao": "Aprovada", "rejeitada_coordenacao": "Rejeitada",
                "aguardando_coordenacao": "Aguardando"}.get(c.get("status", ""), c.get("status", "—").replace("_", " ").capitalize())
    m3.metric("Coordenação", situacao)
    if orc and c.get("total_centavos"):
        st.progress(min(1.0, c["total_centavos"] / orc), text="Uso do orçamento")
    for it in c.get("itens", []):
        v = it.get("vencedora")
        st.markdown(f"**{it['quantidade']} × {it['nome']}**")
        if v:
            st.success(f"Escolhida: {v['loja']} — {v['total_brl']} em {v['prazo_dias']} dias ({v['oferta_id']})",
                       icon=":material/check_circle:")
        linhas = [{"Loja": a["loja"], "Total": a["total_brl"], "Atende": "sim" if a["atende"] else "não",
                   "Motivo do descarte": ", ".join(MOTIVOS.get(m, m) for m in a["motivos"]) or "—"} for a in it.get("alternativas", [])]
        st.dataframe(linhas, hide_index=True, width="stretch")
    if c.get("explicacao"):
        st.caption(c["explicacao"])
    if c.get("politicas"):
        st.caption("Políticas consultadas: " + ", ".join(p["fonte_id"] for p in c["politicas"]))


def controles_hitl(chave: str, v: dict) -> dict | None:
    """Desenha aprovar/rejeitar/editar para o interrupt pendente; devolve a decisão quando clicada."""
    st.markdown(f'<div class="av-hitl">✋ <b>Decisão humana necessária.</b> {html.escape(v.get("mensagem", ""))}</div>',
                unsafe_allow_html=True)
    if v.get("tipo") == "aprovacao_compra":
        for it in v.get("itens", []):
            st.write(f"- {it['quantidade']} × {it['item']} → {it['loja']} ({it['total']})")
        a, r, _ = st.columns([1, 1, 3])
        if a.button("Aprovar compra", key=f"{chave}-aprovar", type="primary", icon=":material/thumb_up:"):
            return {"acao": "aprovar", "coordenador": "coordenação (UI)"}
        if r.button("Rejeitar", key=f"{chave}-rejeitar", icon=":material/thumb_down:"):
            return {"acao": "rejeitar", "coordenador": "coordenação (UI)"}
        return None
    notas = v.get("notas_propostas", {})
    for achado in v.get("achados_auditor", []):
        st.caption(f"Auditor: {achado}")
    a, r, _ = st.columns([1, 1, 3])
    if a.button("Aprovar notas", key=f"{chave}-aprovar", type="primary", icon=":material/thumb_up:"):
        return {"acao": "aprovar", "professor": "professor(a) (UI)"}
    if r.button("Rejeitar", key=f"{chave}-rejeitar", icon=":material/thumb_down:"):
        return {"acao": "rejeitar", "professor": "professor(a) (UI)"}
    with st.expander("Editar notas antes de aprovar"):
        cols = st.columns(5)
        novas = {c: cols[i].number_input(c, 0, 200, int(n), step=40, key=f"{chave}-ed-{c}")
                 for i, (c, n) in enumerate(sorted(notas.items()))}
        if st.button("Salvar edição e retomar", key=f"{chave}-editar", icon=":material/edit:"):
            return {"acao": "editar", "notas": {c: n for c, n in novas.items() if n != notas.get(c)},
                    "professor": "professor(a) (UI)"}
    return None


def ciclo_hitl(chave: str, apos) -> None:
    """Se houver interrupt pendente para `chave`, mostra controles e retoma com Command(resume=...)."""
    pend = st.session_state.pend.get(chave)
    if not pend:
        return
    dec = controles_hitl(chave, pend["valor"])
    if dec:
        valores, intr, _ = executar(Command(resume=dec), pend["thread"], "Retomando com sua decisão…")
        st.session_state.pend[chave] = {"thread": pend["thread"], "valor": intr} if intr else None
        apos(valores)
        st.rerun()


aba_chat, aba_corr, aba_cop, aba_pedro, aba_bast = st.tabs(
    ["💬 Assistente", "📝 Corretor ENEM", "📚 Copiloto do professor", "🛒 Pedro Escolar", "🔎 Bastidores"])

# ------------------------------------------------------------------ 1. assistente (supervisor)
SUGESTOES = {
    "Plano de aula BNCC": "Crie um plano de aula de matemática para o 6º ano sobre frações equivalentes, turma com um aluno com TEA",
    "Corrigir redação": "Corrija esta redação",
    "Cotar kit de robótica": "Preciso comprar 8 kits de robótica para o 8º ano, orçamento de R$ 3.000, prazo máximo de 15 dias, entrega no CEP 01310-100",
}


def guardar_chat(valores: dict) -> None:
    if valores.get("resposta"):
        st.session_state.chat.append({"role": "assistant", "content": valores["resposta"],
                                      "passos": st.session_state.ultima.get("passos", [])})


with aba_chat:
    st.caption("Escreva o pedido como falaria com a coordenação. O roteador decide qual agente atende.")
    cols = st.columns(len(SUGESTOES))
    sugerida = None
    for col, (rot, texto) in zip(cols, SUGESTOES.items()):
        if col.button(rot, key=f"sug-{rot}", width="stretch"):
            sugerida = texto
    for m in st.session_state.chat:
        with st.chat_message(m["role"], avatar="🧑‍🏫" if m["role"] == "user" else "🍎"):
            if m.get("passos"):
                st.markdown(html_timeline(m["passos"]).split("</div>")[0] + "</div>", unsafe_allow_html=True)
            st.markdown(m["content"].replace("\n", "  \n"))
    ciclo_hitl("chat", guardar_chat)
    pedido = st.chat_input("Ex.: plano de aula de ciências do 8º ano sobre circuitos elétricos", key="pedido") or sugerida
    if pedido:
        st.session_state.chat.append({"role": "user", "content": pedido})
        red = tema = None
        if pedido == SUGESTOES["Corrigir redação"]:
            r = redacoes()[0]
            red, tema = r["texto"], temas()[r["tema"]]
        with st.chat_message("assistant", avatar="🍎"):
            valores, intr, _ = executar(entrada(pedido, red, tema), thread("chat"), "Roteando o pedido…")
        if intr:
            st.session_state.pend["chat"] = {"thread": thread("chat"), "valor": intr}
        else:
            guardar_chat(valores)
        st.rerun()

# ------------------------------------------------------------------ 2. corretor ENEM
AMOSTRAS = {f"{r['id']} · {temas()[r['tema']][:58]}": r for r in redacoes()}


def guardar_corr(valores: dict) -> None:
    st.session_state.corr = {"correcao": valores.get("correcao") or {}, "resposta": valores.get("resposta", "")}


with aba_corr:
    esq, dir_ = st.columns([3, 2], gap="large")
    with esq:
        origem = st.radio("Redação", ["Amostra sintética", "Colar texto"], horizontal=True, key="corr-origem")
        if origem == "Amostra sintética":
            escolha = st.selectbox("Amostra", list(AMOSTRAS), key="corr-amostra")
            r = AMOSTRAS[escolha]
            texto_red, tema_red = r["texto"], temas()[r["tema"]]
            with st.expander("Ler a redação"):
                st.markdown(f'<div class="av-folha">{html.escape(texto_red)}</div>', unsafe_allow_html=True)
        else:
            tema_red = st.selectbox("Tema", list(temas().values()), key="corr-tema")
            texto_red = st.text_area("Cole a redação", height=220, key="corr-texto")
        revisar = st.toggle("Exigir revisão do(a) professor(a) antes de publicar a nota", value=True, key="corr-hitl")
        if st.button("Corrigir redação", type="primary", icon=":material/rate_review:", key="corr-go",
                     disabled=not (texto_red or "").strip()):
            st.session_state.corr = {}
            th = thread("corretor-" + uuid.uuid4().hex[:4])
            valores, intr, _ = executar(entrada("Corrija esta redação", texto_red, tema_red, exigir_revisao=revisar),
                                        th, "10 avaliadores corrigindo em paralelo…")
            st.session_state.pend["corr"] = {"thread": th, "valor": intr} if intr else None
            guardar_corr(valores)
            st.rerun()
    with dir_:
        st.markdown("**Como funciona**")
        st.caption("C1–C5 avaliadas por dois avaliadores independentes cada, consenso ponderado, auditor "
                   "com a regra de discrepância do INEP e devolutiva revisada por Reflexion. "
                   "Nenhuma nota sai sem a sua aprovação quando a revisão está ligada.")
    pend = st.session_state.pend.get("corr")
    corr = st.session_state.corr.get("correcao") or {}
    if pend:
        mostrar_notas(pend["valor"]["notas_propostas"], pend["valor"]["total_proposto"], "proposta do consenso")
        ciclo_hitl("corr", guardar_corr)
    elif corr:
        mostrar_notas(corr["notas"], corr["total"],
                      "aprovada pelo(a) professor(a)" if corr.get("revisado_por_professor") else "nota do consenso")
        a, b = st.columns(2, gap="large")
        with a:
            st.markdown("**Parecer do auditor**")
            for x in corr.get("auditoria") or ["Sem achados: as notas são coerentes com a grade."]:
                st.write(f"- {x}")
            if corr.get("degradado"):
                st.warning("Avaliadas por fallback (watchdog): " + ", ".join(corr["degradado"]))
        with b:
            st.markdown("**Devolutiva ao estudante** (revisada por Reflexion)")
            st.markdown(f'<div class="av-folha">{html.escape(corr.get("devolutiva", ""))}</div>', unsafe_allow_html=True)

# ------------------------------------------------------------------ 3. copiloto
COR_NIVEL = {"fácil": "#2F6B4F", "médio": "#C98A12", "desafio": "#B8453A"}
ICONE_TIPO = {"múltipla escolha": "☑", "aberta": "✎", "prática": "✋"}


def _esc(t) -> str:
    return html.escape(str(t or ""))


def card_exercicio(e: dict, dua: bool) -> None:
    nivel = e.get("nivel", "médio")
    cab = (f'<div class="av-ex-cab"><span class="av-num">{_esc(e.get("numero"))}</span>'
           f'<span class="av-bncc" title="{_esc(descricao_bncc(e.get("habilidade", "")))}">{_esc(e.get("habilidade"))}</span>'
           f'<span class="av-nivel" style="background:{COR_NIVEL.get(nivel, "#55645B")}">{_esc(nivel)}'
           + (f' · {_esc(e["bloom"])}' if e.get("bloom") else "") + '</span>'
           f'<span class="av-meta">{ICONE_TIPO.get(e.get("tipo"), "")} {_esc(e.get("tipo"))}</span>'
           f'<span class="av-meta av-tempo">⏱ {_esc(e.get("tempo_min"))} min</span></div>')
    alts = "".join(f'<li><b>{"ABCDEFGH"[i]}</b> {_esc(a)}</li>' for i, a in enumerate(e.get("alternativas") or []))
    corpo = f'<p class="av-enun">{_esc(e.get("enunciado"))}</p>' + (f'<ol class="av-alts">{alts}</ol>' if alts else "")
    with st.container(border=True, key=f"ex-{e.get('numero')}"):
        st.markdown(cab, unsafe_allow_html=True)
        if dua and e.get("versao_dua"):
            o, d = st.columns(2, gap="medium")
            o.markdown('<div class="av-rot">Original</div>' + corpo, unsafe_allow_html=True)
            d.markdown('<div class="av-dua"><div class="av-rot">Versão adaptada (DUA)</div>'
                       f'<p>{_esc(e["versao_dua"]).replace(chr(10), "<br>")}</p>'
                       + (f'<small>🖼 Apoio visual: {_esc(e["apoio_visual"])}</small>' if e.get("apoio_visual") else "")
                       + '</div>', unsafe_allow_html=True)
        else:
            st.markdown(corpo, unsafe_allow_html=True)
        with st.expander("Ver gabarito", icon=":material/key:"):
            st.markdown(e.get("gabarito") or "—")


def mostrar_plano(p: dict) -> None:
    habs = "".join(f'<span class="av-bncc" title="{_esc(descricao_bncc(h))}">{_esc(h)}</span>' for h in p["habilidades"])
    tempo_total = sum(int(e.get("tempo_min") or 0) for e in p["exercicios"])
    st.markdown(f'''<div class="av-plano"><div class="av-plano-tit">{_esc(p["titulo"])}</div>
<div class="av-plano-meta"><span>🏫 Turma: ____</span><span>🎓 {_esc(rotulo_ano(p["ano"]))}</span>
<span>📘 {_esc(p["componente"])}</span><span>⏰ {_esc(p["duracao_min"])} min</span>
<span>📝 {len(p["exercicios"])} exercícios · {tempo_total} min</span></div>
<div class="av-plano-habs">BNCC {habs}</div></div>''', unsafe_allow_html=True)
    a, b = st.columns([1, 1], gap="large")
    with a:
        st.markdown("**Objetivos**")
        for o in p["objetivos"]:
            st.write(f"- {o}")
    with b:
        st.markdown("**Sequência didática**")
        st.markdown('<ol class="av-tl">' + "".join(f"<li>{_esc(e)}</li>" for e in p["etapas"]) + "</ol>",
                    unsafe_allow_html=True)
    st.markdown("#### 📄 Folha de exercícios")
    c1, c2, c3 = st.columns([1.2, 1, 1])
    dua = c1.toggle("Versão adaptada (DUA)", value=bool(p.get("adaptacoes_dua")), key="cop-dua")
    c2.download_button("Baixar folha do aluno (sem gabarito)", gerar_docx(p, professor=False),
                       file_name="folha_aluno.docx", icon=":material/download:", key="dl-aluno", width="stretch",
                       mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    c3.download_button("Baixar versão do professor (com gabarito)", gerar_docx(p, professor=True),
                       file_name="folha_professor.docx", icon=":material/school:", key="dl-prof", width="stretch",
                       mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    for e in p["exercicios"]:
        card_exercicio(e, dua)
    if p.get("adaptacoes_dua"):
        with st.expander("Adaptações DUA da turma", icon=":material/accessibility_new:"):
            for d in p["adaptacoes_dua"]:
                st.write(f"- {d}")

COMPONENTES = ["Matemática", "Língua Portuguesa", "Ciências", "História", "Geografia", "Arte", "Educação Física", "Inglês"]

with aba_cop:
    with st.form("form-plano"):
        c1, c2, c3 = st.columns([1, 2, 1])
        ano = c1.selectbox("Ano", list(range(1, 10)), index=5, format_func=lambda a: f"{a}º ano")
        comp = c2.selectbox("Componente", COMPONENTES)
        dur = c3.number_input("Duração (min)", 30, 150, 50, step=10)
        tema_aula = st.text_input("Tema da aula", "frações equivalentes")
        nec = st.multiselect("Necessidades da turma (DUA)", ["TEA", "TDAH", "dislexia"], default=["TEA"])
        gerar = st.form_submit_button("Gerar plano de aula", type="primary", icon=":material/auto_stories:")
    if gerar:
        ped = (f"Crie um plano de aula de {comp.lower()} para o {ano}º ano sobre {tema_aula}, {dur} minutos"
               + (f", turma com aluno(s) com {', '.join(nec)}" if nec else ""))
        valores, _, _ = executar(entrada(ped), thread("copiloto"), "Copiloto planejando…")
        st.session_state.plano = {"pedido": ped, "plano": valores.get("plano") or {}, "resposta": valores.get("resposta", "")}
    p = st.session_state.plano.get("plano") or {}
    if p.get("titulo"):
        mostrar_plano(p)
        if p.get("pendencias_revisor"):
            st.warning("Pendências do revisor: " + "; ".join(p["pendencias_revisor"]))
        alunos = st.number_input("Alunos na turma", 5, 60, 32, key="cop-alunos")
        if st.button("Cotar materiais com Pedro Escolar", icon=":material/shopping_cart:", key="cop-cotar"):
            ped = st.session_state.plano["pedido"] + f" e cote os materiais necessários para {alunos} alunos, CEP 01310-100"
            th = thread("plano-compras-" + uuid.uuid4().hex[:4])
            valores, intr, _ = executar(entrada(ped), th, "Copiloto → materiais do plano → Pedro Escolar…")
            st.session_state.compra = valores.get("compra") or {}
            st.session_state.pend["pedro"] = {"thread": th, "valor": intr} if intr else None
            st.session_state.plano["cotado"] = True
            st.rerun()
        if st.session_state.plano.get("cotado"):
            st.info("Cotação pronta na aba Pedro Escolar.", icon=":material/shopping_cart:")
    else:
        st.caption("Preencha o formulário para gerar um plano com códigos BNCC validados, exercícios e adaptações DUA.")

# ------------------------------------------------------------------ 4. Pedro Escolar
def guardar_compra(valores: dict) -> None:
    st.session_state.compra = valores.get("compra") or {}


with aba_pedro:
    st.caption("Compras da escola comparadas em código (preço, prazo, estoque, pedido mínimo). "
               "Acima de R$ 2.000 a coordenação aprova antes de fechar.")
    with st.form("form-compra"):
        ped_compra = st.text_area("Pedido de compra", SUGESTOES["Cotar kit de robótica"], height=80)
        cotar = st.form_submit_button("Cotar", type="primary", icon=":material/request_quote:")
    if cotar:
        th = thread("compras-" + uuid.uuid4().hex[:4])
        valores, intr, _ = executar(entrada(ped_compra), th, "Pedro Escolar comparando ofertas…")
        st.session_state.compra = valores.get("compra") or {}
        st.session_state.pend["pedro"] = {"thread": th, "valor": intr} if intr else None
        st.rerun()
    ciclo_hitl("pedro", guardar_compra)
    if st.session_state.pend.get("pedro"):
        st.caption("A cotação completa aparece depois da decisão da coordenação.")
    mostrar_compra(st.session_state.compra)

# ------------------------------------------------------------------ 5. bastidores
with aba_bast:
    a, b = st.columns([1, 1], gap="large")
    with a:
        st.markdown("**Arquitetura do grafo**")
        if (DOCS / "arquitetura.png").exists():
            st.image(str(DOCS / "arquitetura.png"), width=520)
    with b:
        st.markdown("**Última execução**")
        ult = st.session_state.ultima
        if ult.get("passos"):
            st.caption(f"Thread `{ult['thread']}`")
            st.markdown(html_timeline(ult["passos"]), unsafe_allow_html=True)
            st.caption("Trajetória registrada no estado: " + " → ".join(ult.get("trajetoria", [])))
        else:
            st.caption("Rode um pedido em qualquer aba para ver a trajetória aqui.")
        st.markdown("**Observabilidade**")
        if LANGSMITH_ON:
            host = "aws.smith.langchain.com" if "aws" in os.getenv("LANGSMITH_ENDPOINT", "") else "smith.langchain.com"
            st.link_button("Abrir o projeto no LangSmith", f"https://{host}/", icon=":material/monitoring:")
            st.caption(f"Projeto `{os.getenv('LANGSMITH_PROJECT', 'aula-viva')}` · runs com nome `aula-viva-ui`.")
        else:
            st.caption("LangSmith desligado (sem chave). Os scripts gravam o trace local em `traces/*.jsonl`.")
    if (DOCS / "kanban_rubrica.png").exists():
        with st.expander("Kanban da rubrica (R1–R29)"):
            st.image(str(DOCS / "kanban_rubrica.png"), width="stretch")
