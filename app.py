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
import time
import uuid
from pathlib import Path

import streamlit as st
from langgraph.types import Command

from aula_viva.dados import redacoes, temas
from aula_viva.folha import descricao_bncc, gerar_docx, rotulo_ano
from langgraph.checkpoint.memory import MemorySaver

from aula_viva.grafo import construir_grafo, entrada, resultado_estruturado
from aula_viva.llm import modo_llm
from aula_viva.observabilidade import configurar_langsmith
from aula_viva.pedro_escolar import ROTULOS as MOTIVOS
from aula_viva import ui_visual as vis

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
        return {"agente": agente or no, "base": no, "no": rotulo(no), "detalhe": detalhe[:160], "topo": not ns}
    return None


NOS_TRILHA = AGENTES_TOPO | {"guardrail_entrada", "hitl", "aprovacao_coordenacao"}


def trilha_agentes(passos: list[dict]) -> list[str]:
    """Guardrail → Roteador → Corretor → Revisão humana → … (nós de topo + HITL, sem repetições seguidas).
    Devolve os nomes crus dos nós; a cor do chip vem da camada (mesmas cores dos diagramas)."""
    trilha: list[str] = []
    for p in passos:
        chave = p.get("base") if p.get("base") in ("hitl", "aprovacao_coordenacao") else p["agente"]
        if chave in NOS_TRILHA and (not trilha or trilha[-1] != chave):
            trilha.append(chave)
    return trilha


def html_chips(trilha: list[str]) -> str:
    return '<span class="av-seta">→</span>'.join(
        f'<span class="av-chip" style="background:{vis.CAMADAS[vis.camada(t)]["cor"]}" '
        f'title="camada: {vis.CAMADAS[vis.camada(t)]["rotulo"]}">{html.escape(rotulo(t))}</span>' for t in trilha)


def html_timeline(passos: list[dict], ao_vivo: bool = False) -> str:
    chips = html_chips(trilha_agentes(passos))
    itens = "".join(
        f'<li class="{"av-topo" if p.get("topo") else "av-sub"}"><b>{html.escape(p["no"])}</b>'
        + (f' <span>{html.escape(p["detalhe"])}</span>' if p["detalhe"] else "") + "</li>"
        for p in passos[-14:])
    pulso = '<span class="av-pulso"></span>' if ao_vivo else ""
    return f'<div class="av-trilha">{pulso}{chips}</div><ul class="av-linha">{itens}</ul>'


def executar(inp, thread: str, rotulo_status: str):
    """Roda (ou retoma) o grafo com streaming e devolve (valores, interrupt_pendente, passos).

    Além da linha do tempo, guarda em `st.session_state.ultima` o que a aba Bastidores mostra: duração de cada nó
    (callback `vis.Medidor`, só leitura), nº de chamadas LLM, retries do watchdog, HITL e os dados intermediários do
    Corretor que já vêm no stream dos subgrafos (rodadas do consenso, discrepância INEP, auditoria)."""
    grafo = obter_grafo()
    medidor = vis.Medidor()
    cfg = {"configurable": {"thread_id": thread}, "run_name": "aula-viva-ui", "callbacks": [medidor]}
    retomando = isinstance(inp, Command) and st.session_state.ultima.get("thread") == thread
    ant = st.session_state.ultima if retomando else {}
    passos: list[dict] = []
    extras: dict = dict(ant.get("extras") or {})
    retries = 0
    with st.status(rotulo_status, expanded=True) as caixa:
        quadro = st.empty()
        base = ant.get("passos", [])
        for chunk in grafo.stream(inp, cfg, stream_mode=["updates", "custom"], subgraphs=True):
            _, tipo, dado = chunk
            if tipo == "custom" and isinstance(dado, dict) and dado.get("evento") in ("timeout", "erro"):
                retries += 1
            if tipo == "updates":
                for no, upd in (dado or {}).items():
                    if no == "consenso" and upd:
                        extras |= {"rodadas": upd.get("rodadas_consenso"), "discrepancia": upd.get("discrepancia")}
                    elif no == "auditor" and upd:
                        extras["auditoria"] = upd.get("auditoria")
            p = descrever(chunk)
            if p:
                passos.append(p)
                quadro.markdown(html_timeline(base + passos, ao_vivo=True), unsafe_allow_html=True)
        estado = grafo.get_state(cfg)
        intr = [i.value for t in estado.tasks for i in t.interrupts]
        quadro.markdown(html_timeline(base + passos), unsafe_allow_html=True)
        caixa.update(label="Aguardando sua decisão" if intr else "Concluído", state="complete", expanded=False)
    med = medidor.resumo()
    desloc = ant.get("total_ms", 0)
    nos = ant.get("nos", []) + [n | {"inicio_ms": n["inicio_ms"] + desloc, "retomada": retomando} for n in med["nos"]]
    passos = base + passos
    st.session_state.ultima = {
        "thread": thread, "passos": passos, "trajetoria": estado.values.get("trajetoria", []), "nos": nos,
        "llm": ant.get("llm", 0) + med["llm"], "total_ms": desloc + med["total_ms"],
        "retries": ant.get("retries", 0) + retries, "hitl": bool(ant.get("hitl") or intr), "extras": extras,
        "quando": time.strftime("%H:%M:%S")}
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
for k, v in {"chat": [], "pend": {}, "corr": {}, "plano": {}, "compra": {}, "ultima": {}, "corr_extra": {},
             "hitl_log": []}.items():
    st.session_state.setdefault(k, v)


# ------------------------------------------------------------------ estilo
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Caveat:wght@600;700&display=swap');
.stApp { background-color: #F6F4EC;
  background-image: repeating-linear-gradient(transparent 0 31px, rgba(120,150,185,.14) 31px 32px); }
/* pauta só nas margens: a coluna de conteúdo é papel liso (o texto nunca cruza uma linha) com a margem vermelha do caderno */
.block-container { padding-top: 3.4rem; max-width: 1180px; background: #FCFBF6; min-height: 100vh;
  border-left: 2px solid rgba(224,122,107,.45); box-shadow: 1px 0 0 #ECE8DC, 0 0 24px rgba(30,42,36,.04); }
[data-testid="stChatMessage"] { background: #FFFFFF; border: 1px solid #E6E9E0; border-radius: 12px; padding: 12px 14px; }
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
.av-chip { color: #FFFFFF; border-radius: 999px; padding: 3px 12px; font-weight: 700; font-size: .85rem; }
.av-leg { display: flex; flex-wrap: wrap; gap: 6px 14px; font-size: .8rem; color: #55645B; margin: 2px 0 8px; }
.av-leg i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 5px; vertical-align: -1px; }
.av-nota-sig { background: #F4F7F2; border-left: 3px solid #9AA5A0; border-radius: 6px; padding: 6px 10px; margin: 2px 0 12px;
  font-size: .84rem; color: #3D4A43; line-height: 1.45; }
.av-nota-sig b { color: #23423A; }
.av-gauge { position: relative; background: #FFFFFF; border: 1px solid #D9DFD3; border-radius: 12px; padding: 12px 16px 10px; margin: 4px 0 6px; }
.av-g-top { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
.av-g-de { color: #55645B; font-weight: 600; }
.av-g-faixa { color: #FFF; border-radius: 999px; padding: 2px 12px; font-weight: 800; font-size: .85rem; }
.av-g-tit { color: #55645B; font-size: .9rem; margin-left: auto; }
.av-g-trilho { height: 14px; background: #EEF2EA; border-radius: 7px; overflow: hidden; }
.av-g-trilho i { display: block; height: 100%; border-radius: 7px; }
.av-g-pista { position: relative; }  /* o marcador se posiciona na pista, não na caixa (1000 não vaza) */
.av-g-marca { position: absolute; top: -10px; width: 0; height: 0; border-left: 7px solid transparent; border-right: 7px solid transparent;
  border-top: 9px solid #1E2A24; }
.av-g-segs { display: flex; gap: 3px; margin-top: 6px; }
.av-g-seg { border-top: 4px solid var(--c); opacity: .55; padding-top: 3px; font-size: .74rem; color: #3D4A43; line-height: 1.2; min-width: 0; }
.av-g-seg span { display: block; font-weight: 700; overflow-wrap: anywhere; }
.av-g-seg em { font-style: normal; color: #6B7A71; }
.av-g-seg.av-g-on { opacity: 1; } .av-g-seg.av-g-on span { color: var(--c); }
.av-ck { list-style: none; margin: 0; padding: 0; }
.av-ck li { display: flex; gap: 10px; align-items: flex-start; background: #FFFFFF; border: 1px solid #D9DFD3; border-radius: 10px;
  padding: 8px 12px; margin-bottom: 6px; }
.av-ck li.av-ck-alerta { border-color: #E9B3AC; background: #FDF4F2; }
.av-ck li.av-ck-pendente { border-color: #9ED8E5; background: #F0FBFD; }
.av-ck-ic { flex: none; width: 24px; height: 24px; border-radius: 50%; color: #FFF; font-weight: 800; display: grid; place-items: center;
  font-size: .85rem; margin-top: 1px; }
.av-ck b { display: block; color: #1E2A24; font-size: .93rem; } .av-ck small { color: #4B5A52; font-size: .83rem; line-height: 1.4; }
.av-alerta-inep { background: #FDF4F2; border: 1px solid #E9B3AC; border-left: 5px solid #C0392B; border-radius: 8px; padding: 8px 12px;
  color: #7A231A; font-size: .9rem; margin: 4px 0 8px; }
.av-vt { list-style: none; margin: 0; padding: 0 0 0 4px; border-left: 2px solid #D9DFD3; }
.av-vt li { display: grid; grid-template-columns: 26px minmax(150px, 1.3fr) 1fr 70px; align-items: center; gap: 8px;
  padding: 3px 0 3px 0; margin-left: -14px; font-size: .86rem; }
.av-vt li.av-vt-sub { padding-left: 22px; grid-template-columns: 26px minmax(128px, 1.3fr) 1fr 70px; }
.av-vt-ic { width: 22px; height: 22px; border-radius: 50%; color: #FFF; font-size: .75rem; font-weight: 800; display: grid; place-items: center;
  box-shadow: 0 0 0 3px #FCFBF6; }
.av-vt-nome { border-left: 4px solid; padding-left: 7px; font-weight: 600; color: #1E2A24; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.av-vt li.av-vt-sub .av-vt-nome { font-weight: 500; color: #3D4A43; }
.av-vt-barra { height: 8px; background: #EEF2EA; border-radius: 4px; overflow: hidden; } .av-vt-barra i { display: block; height: 100%; opacity: .8; }
.av-vt li.av-vt-sep { grid-template-columns: 26px 1fr; color: #0E6F86; font-size: .8rem; font-style: italic; }
.av-vt-ms { text-align: right; font-variant-numeric: tabular-nums; color: #3D4A43; font-size: .8rem; }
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
.av-nota div.v small { font-size: .8rem; color: #6B7A71; font-weight: 600; margin-left: 2px; }
.av-nota b { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.av-plano.av-plano-chat { padding: 10px 16px; margin-bottom: 8px; } .av-plano-chat .av-plano-tit { font-size: 1.9rem; }
.av-exs { list-style: none; margin: 4px 0 10px; padding: 0; }
[data-testid="stMarkdownContainer"] ul.av-exs, [data-testid="stMarkdownContainer"] ul.av-ck { padding-left: 0; margin-left: 0; }
[data-testid="stMarkdownContainer"] ul.av-exs > li, [data-testid="stMarkdownContainer"] ul.av-ck > li { margin-left: 0; margin-right: 0; }
.av-exs li { display: flex; align-items: center; gap: 8px; background: #FFFFFF; border: 1px solid #D9DFD3; border-radius: 10px;
  padding: 6px 10px; margin-bottom: 6px; }
.av-num.av-num-p { width: 26px; height: 26px; font-size: .9rem; border-radius: 8px; flex: none; }
.av-exs .av-nivel, .av-exs .av-bncc, .av-exs .av-meta { flex: none; }
.av-ex-txt { flex: 1; min-width: 0; font-size: .9rem; color: #1E2A24; line-height: 1.4; }
.av-oferta { background: #FFFFFF; border: 1px solid #D9DFD3; border-left: 6px solid #23423A; border-radius: 10px;
  padding: 10px 14px; margin: 4px 0 6px; }
.av-oferta-nada { border-left-color: #C0392B; }
.av-of-item { font-size: .85rem; color: #55645B; font-weight: 600; }
.av-of-linha { display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; }
.av-of-loja { font-size: 1.15rem; font-weight: 800; color: #1E2A24; }
.av-of-total { font-family: 'Caveat', cursive; font-size: 2.2rem; color: #23423A; margin-left: auto; line-height: 1; }
.av-of-meta { display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: .82rem; color: #55645B; }
.av-of-econ { color: #2F855A; font-weight: 700; }
.av-of-bncc { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 8px; font-size: .82rem; }
.av-of-bncc-rot { color: #55645B; font-weight: 600; }
.av-bncc-alerta { background: #FDF1E1; color: #8A4B08; border: 1px solid #F0C88A; border-radius: 6px; padding: 1px 8px;
  font-weight: 600; }
@media (max-width: 760px) { .av-exs li { flex-wrap: wrap; } }
@media (max-width: 760px) { .av-vt li { grid-template-columns: 26px 1fr 60px; } .av-vt-barra { display: none; }
  .av-g-seg em { display: none; } }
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
<p>Planeje a aula pela BNCC, compre só o que a BNCC do plano pede (com aprovação da coordenação) e corrija
redações no padrão ENEM com revisão humana — cada pedido vai ao especialista certo.</p><div class="av-giz"></div></div>""",
            unsafe_allow_html=True)
st.write("")


# ------------------------------------------------------------------ componentes reutilizados
def nota_sig(txt: str) -> None:
    """Nota curta 'o que significa' sob cada figura (preferência do Efrain: toda figura explica a leitura)."""
    st.markdown(f'<div class="av-nota-sig"><b>O que significa:</b> {txt}</div>', unsafe_allow_html=True)


def registrar_hitl(aba: str, dec: dict, valor: dict) -> None:
    total = valor.get("total_proposto")
    st.session_state.hitl_log.append({
        "Quando": dec.get("quando", ""), "Aba": aba, "Quem": dec.get("professor") or dec.get("coordenador") or "—",
        "Decisão": {"aprovar": "aprovou", "rejeitar": "rejeitou", "editar": "editou"}.get(dec.get("acao"), dec.get("acao")),
        "Proposta": f"{total}/1000" if total is not None else ", ".join(f"{i['loja']} ({i['total']})" for i in valor.get("itens", [])),
        "Alterações": ", ".join(f"{c}→{n}" for c, n in (dec.get("notas") or {}).items()) or "—"})


def painel_notas(linhas: list[dict], total: int, titulo: str) -> None:
    """(a) A × B × consenso por competência  +  (b) total /1000 com faixa."""
    st.markdown(vis.html_gauge(total, titulo), unsafe_allow_html=True)
    nota_sig("a barra vai de 0 a 1000 e a cor mostra a faixa da nota (Excelente a partir de 900). "
             "É a nota que o(a) estudante recebe se for publicada.")
    if not linhas:
        return
    div = vis.resumo_divergencia(linhas)
    if div["discrepante"]:
        motivos = []
        if div["comps_discrepantes"]:
            motivos.append(f"|A−B| > {vis.LIMITE_COMP} em {', '.join(div['comps_discrepantes'])}")
        if div["total_discrepante"]:
            motivos.append(f"diferença no total {div['dif_total']} > {vis.LIMITE_TOTAL}")
        st.markdown(f'<div class="av-alerta-inep"><b>Discrepância INEP:</b> {html.escape("; ".join(motivos))}. '
                    "Como no ENEM, a nota vai para um terceiro avaliador: aqui, o(a) professor(a).</div>",
                    unsafe_allow_html=True)
    cor_dif = vis.COR["alerta"] if div["total_discrepante"] else "#55645B"
    st.markdown(f"**Duas leituras independentes por competência** · total A = {div['total_a']}, B = {div['total_b']} "
                f"<span style='color:{cor_dif};font-weight:700'>(diferença {div['dif_total']}"
                f"{' > ' + str(vis.LIMITE_TOTAL) if div['total_discrepante'] else ''})</span>", unsafe_allow_html=True)
    st.altair_chart(vis.grafico_competencias(linhas), width="stretch")
    deb = ", ".join(div["debates"]) or "nenhuma"
    nota_sig(f"cada competência foi lida por dois avaliadores (A analítico, B holístico). O número em cima é a "
             f"diferença entre eles: cinza = concordam, âmbar = diferença > {vis.LIMITE_DEBATE} e o consenso ponderado "
             f"abriu uma rodada de ajuste (aqui: {deb}), vermelho = diferença > {vis.LIMITE_COMP}, a regra do INEP que "
             "manda a redação para revisão humana. A barra verde-escura é a nota de consenso.")


def painel_auditor(itens: list[dict]) -> None:
    st.markdown("**Parecer do auditor**")
    st.markdown(vis.html_checklist(itens), unsafe_allow_html=True)
    nota_sig("o auditor confere a saída contra a grade oficial do INEP antes de publicar: ✓ ok, ! precisa de "
             "atenção, … aguardando alguém.")


def painel_devolutiva(texto: str, notas: dict, justificativas: dict, compacto: bool = False) -> None:
    st.markdown("**Devolutiva ao estudante**" + ("" if compacto else " (revisada por Reflexion)"))
    abertura, partes, fecho = vis.dividir_devolutiva(texto)
    if abertura:
        st.markdown(abertura.replace("\n", "  \n"))
    if not partes:
        return
    pior = min(notas, key=lambda c: (notas[c], c)) if notas else None
    empate = bool(pior) and notas[pior] == max(notas.values())   # todas iguais: nenhuma se destaca
    abrir = (partes and next(iter(vis.COMPETENCIAS))) if empate else pior
    if empate:
        pior = None
    for c in vis.COMPETENCIAS:
        if c not in partes and c not in justificativas:
            continue
        n = notas.get(c)
        with st.expander(f"{c} · {vis.COMP_NOMES[c]} — {n}/200" + ("  · ponto a melhorar" if c == pior else ""),
                         expanded=(c == abrir), icon=":material/edit_note:"):
            st.markdown(partes.get(c, "—"))
            if justificativas.get(c) and justificativas[c][:60] not in partes.get(c, ""):
                st.caption("Justificativa do avaliador A: " + justificativas[c][:400])
    if fecho:
        st.markdown(fecho.replace("\n", "  \n"))
    if compacto:
        return
    nota_sig("uma caixa por competência; a de menor nota abre sozinha porque é por onde o(a) estudante deve "
             "começar a reescrever (se todas empatam, abre a C1).")


def log_hitl() -> None:
    if not st.session_state.hitl_log:
        return
    with st.expander(f"Registro de decisões humanas ({len(st.session_state.hitl_log)})", icon=":material/history:"):
        st.dataframe(st.session_state.hitl_log[::-1], hide_index=True, width="stretch")
        nota_sig("cada aprovação, edição ou rejeição fica registrada com quem decidiu e quando, a trilha de "
                 "auditoria do HITL.")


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
    itens = c.get("itens", [])
    com_plano = bool(c.get("habilidades_plano"))
    if com_plano:
        st.markdown(vis.html_chips_bncc(c["habilidades_plano"]).replace("Habilidade do plano", "BNCC do plano"),
                    unsafe_allow_html=True)
        st.write("")
    for a in c.get("alertas_bncc") or []:
        st.warning(a, icon=":material/link_off:")
    for it in itens:
        v = it.get("vencedora")
        st.markdown(f"**{it['quantidade']} × {it['nome']}**")
        st.markdown(vis.html_chips_bncc(it.get("habilidades_bncc"), com_plano), unsafe_allow_html=True)
        if v:
            st.success(f"Escolhida: {v['loja']} — {v['total_brl']} em {v['prazo_dias']} dias ({v['oferta_id']})",
                       icon=":material/check_circle:")
        dl = vis.dados_lojas(it)
        if dl:
            # a linha de orçamento só é comparável loja a loja quando o pedido tem um único item
            st.altair_chart(vis.grafico_lojas(dl, orc if len(itens) == 1 else None), width="stretch")
            nota_sig("cada barra é quanto a escola pagaria em cada loja (preço × quantidade + frete). Verde-escuro = "
                     "oferta escolhida; verde-claro = também atende; cinza = descartada (motivo na tabela)."
                     + (" A linha vermelha tracejada é o orçamento: tudo à direita dela estoura." if orc and len(itens) == 1 else ""))
        linhas = [{"Loja": d["loja"], "Preço unit.": vis.brl(d["preco_unit"]) if d["preco_unit"] is not None else "—",
                   "Frete": vis.brl(d["frete"]) if d["frete"] is not None else "—", "Total": d["total_brl"],
                   "Prazo": f"{d['prazo']} dias" if d["prazo"] is not None else "—", "Situação": d["estado"],
                   "Motivo do descarte": ", ".join(MOTIVOS.get(m, m) for m in d["motivos"]) or "—"} for d in dl]
        st.dataframe(linhas, hide_index=True, width="stretch")
    if c.get("explicacao"):
        st.caption(c["explicacao"])
    if c.get("politicas"):
        st.caption("Políticas consultadas: " + ", ".join(p["fonte_id"] for p in c["politicas"]))


def html_cab_plano(p: dict, compacto: bool = False) -> str:
    """Cabeçalho do plano (título, ano, componente, duração, nº de exercícios, códigos BNCC) — aba Copiloto e chat."""
    habs = "".join(f'<span class="av-bncc" title="{_esc(descricao_bncc(h))}">{_esc(h)}</span>' for h in p["habilidades"])
    tempo_total = sum(int(e.get("tempo_min") or 0) for e in p.get("exercicios", []))
    turma = "" if compacto else "<span>🏫 Turma: ____</span>"
    return (f'<div class="av-plano{" av-plano-chat" if compacto else ""}"><div class="av-plano-tit">{_esc(p["titulo"])}</div>'
            f'<div class="av-plano-meta">{turma}<span>🎓 {_esc(rotulo_ano(p["ano"]))}</span>'
            f'<span>📘 {_esc(p["componente"])}</span><span>⏰ {_esc(p["duracao_min"])} min</span>'
            f'<span>📝 {len(p.get("exercicios", []))} exercícios · {tempo_total} min</span></div>'
            f'<div class="av-plano-habs">BNCC {habs}</div></div>')


def _esc(t) -> str:
    return html.escape(str(t or ""))


def aviso_caption(aviso: str | None) -> None:
    if aviso:
        st.caption(":material/info: " + aviso.replace("⚠️", "").strip())


ABA_COPILOTO = "📚 Copiloto do professor"


def abrir_no_copiloto(plano: dict, pedido: str) -> None:
    """Callback do botão do chat: leva o plano para a aba Copiloto (folha completa, DUA, DOCX) e troca de aba."""
    st.session_state.plano = {"pedido": pedido, "plano": plano, "resposta": ""}
    st.session_state.abas = ABA_COPILOTO


def chat_corretor(c: dict, idx: int, aviso: str | None) -> None:
    linhas = vis.dados_competencias(c.get("consenso_rodadas") or [])
    revisado = bool(c.get("revisado_por_professor"))
    st.markdown(vis.html_gauge(c["total"], "aprovada pelo(a) professor(a)" if revisado else "nota do consenso"),
                unsafe_allow_html=True)
    st.markdown(vis.html_notas_chips(c["notas"]), unsafe_allow_html=True)
    achados = c.get("auditoria") or []
    selos = [":green-badge[:material/verified: Revisado por professor(a)]" if revisado
             else ":gray-badge[:material/person_off: Sem revisão do(a) professor(a)]",
             f":orange-badge[:material/fact_check: {len(achados)} achado(s) do auditor]" if achados
             else ":green-badge[:material/fact_check: Auditor sem achados]"]
    if c.get("degradado"):
        selos.append(":red-badge[:material/warning: fallback do watchdog]")
    st.markdown(" ".join(selos))
    esq, dir_ = st.columns([2, 3], gap="medium")
    with esq:
        st.markdown("**Parecer do auditor**")
        st.markdown(vis.html_checklist(vis.checklist_auditor(
            notas=c["notas"], total=c["total"], achados=achados, linhas=linhas, devolutiva=c.get("devolutiva", ""),
            decisao=c.get("decisao_professor"), pendente=False, degradado=c.get("degradado"))), unsafe_allow_html=True)
    with dir_:
        painel_devolutiva(c.get("devolutiva", ""), c["notas"], c.get("justificativas") or {}, compacto=True)
    if linhas:
        with st.expander("Leitura A × B por competência", icon=":material/bar_chart:"):
            st.altair_chart(vis.grafico_competencias(linhas), width="stretch", key=f"chat-ab-{idx}")
    nota_sig("a barra mostra o total de 0 a 1000 e a faixa; cada cartão é uma competência (/200, verde ≥ 160, "
             "âmbar 120, vermelho ≤ 80). A devolutiva abre na competência com menor nota.")
    aviso_caption(aviso)


def chat_pedro(c: dict, idx: int, aviso: str | None) -> None:
    if c.get("status") == "esclarecimento":
        st.info(c.get("mensagem", ""), icon=":material/help:")
        return
    orc = c.get("orcamento_centavos")
    status = {"aprovada_coordenacao": ":green-badge[:material/check_circle: Aprovada pela coordenação]",
              "rejeitada_coordenacao": ":red-badge[:material/cancel: Rejeitada pela coordenação]",
              "aguardando_coordenacao": ":orange-badge[:material/hourglass_top: Aguardando a coordenação]"}.get(
        c.get("status", ""), f":gray-badge[{c.get('status', '—').replace('_', ' ')}]")
    linha = f"**Total do pedido: {c.get('total_brl', '—')}**" + (f" · orçamento {vis.brl(orc)}" if orc else "")
    st.markdown(f"{linha} &nbsp; {status}")
    if orc and c.get("total_centavos"):
        st.progress(min(1.0, c["total_centavos"] / orc), text=f"{c['total_centavos'] / orc:.0%} do orçamento")
    itens = c.get("itens", [])
    com_plano = bool(c.get("habilidades_plano"))
    for a in c.get("alertas_bncc") or []:
        st.warning(a, icon=":material/link_off:")
    for k, it in enumerate(itens):
        st.markdown(vis.html_oferta(it, com_plano), unsafe_allow_html=True)
        dl = vis.dados_lojas(it)
        if len(dl) > 1:
            st.altair_chart(vis.grafico_lojas(dl, orc if len(itens) == 1 else None, compacto=True), width="stretch",
                            key=f"chat-lojas-{idx}-{k}")
    if itens:
        nota_sig("o cartão é a oferta escolhida e os chips azuis são as habilidades BNCC do plano que justificam o item "
                 "(âmbar = sem vínculo); as barras comparam o total em cada loja (verde-escuro = escolhida, "
                 "verde-claro = também atende, cinza = descartada). Detalhes por loja na aba Pedro Escolar.")
    if c.get("explicacao"):
        st.caption(c["explicacao"])
    aviso_caption(aviso)


def chat_copiloto(r: dict, idx: int) -> None:
    p = r["plano"]
    if not p.get("titulo"):                      # consulta de habilidades (sem plano)
        st.markdown("**Habilidades BNCC encontradas**")
        for h in p.get("consulta", []):
            st.markdown(f"- {h}")
        aviso_caption(r.get("aviso"))
        return
    st.markdown(html_cab_plano(p, compacto=True), unsafe_allow_html=True)
    st.markdown(f"**Folha de exercícios** · {len(p.get('exercicios', []))} exercícios"
                + (" · com versão adaptada (DUA)" if p.get("adaptacoes_dua") else ""))
    st.markdown(vis.html_resumo_exercicios(p.get("exercicios", [])), unsafe_allow_html=True)
    if p.get("pendencias_revisor"):
        st.warning("Pendências do revisor: " + "; ".join(p["pendencias_revisor"]), icon=":material/rule:")
    st.button("Abrir no Copiloto", key=f"chat-abrir-{idx}", icon=":material/open_in_new:", type="secondary",
              help="Mostra o plano completo na aba Copiloto: sequência didática, gabarito, DUA e exportação DOCX.",
              on_click=abrir_no_copiloto, args=(p, r.get("pedido", "")))
    if r.get("compra"):
        st.markdown("**Materiais do plano** (cotação do Pedro Escolar)")
        chat_pedro(r["compra"], idx, r.get("aviso_compra"))
    aviso_caption(r.get("aviso"))


def mostrar_resultado_chat(m: dict, idx: int) -> bool:
    """Desenha a resposta do agente com componentes a partir do estado estruturado do grafo
    (`resultado_estruturado`). Devolve False para rotas sem componente próprio (cai no texto)."""
    r = m.get("estruturado") or {}
    if r.get("agente") == "corretor" and r.get("correcao", {}).get("notas"):
        chat_corretor(r["correcao"], idx, r.get("aviso"))
    elif r.get("agente") == "copiloto" and r.get("plano"):
        chat_copiloto(r, idx)
    elif r.get("agente") == "pedro_escolar" and r.get("compra"):
        chat_pedro(r["compra"], idx, r.get("aviso"))
    else:
        return False
    return True


def agora() -> str:
    return time.strftime("%d/%m %H:%M:%S")


def controles_hitl(chave: str, v: dict) -> dict | None:
    """Desenha aprovar/rejeitar/editar para o interrupt pendente; devolve a decisão quando clicada."""
    st.markdown(f'<div class="av-hitl">✋ <b>Decisão humana necessária.</b> {html.escape(v.get("mensagem", ""))}</div>',
                unsafe_allow_html=True)
    if v.get("tipo") == "aprovacao_compra":
        for it in v.get("itens", []):
            bncc = f" · BNCC {', '.join(it['habilidades_bncc'])}" if it.get("habilidades_bncc") else ""
            st.write(f"- {it['quantidade']} × {it['item']} → {it['loja']} ({it['total']}){bncc}")
        for al in v.get("alertas_bncc") or []:
            st.warning(al, icon=":material/link_off:")
        a, r, _ = st.columns([1, 1, 3])
        if a.button("Aprovar compra", key=f"{chave}-aprovar", type="primary", icon=":material/thumb_up:"):
            return {"acao": "aprovar", "coordenador": "coordenação (UI)", "quando": agora()}
        if r.button("Rejeitar", key=f"{chave}-rejeitar", icon=":material/thumb_down:"):
            return {"acao": "rejeitar", "coordenador": "coordenação (UI)", "quando": agora()}
        return None
    notas = v.get("notas_propostas", {})
    a, r = st.columns(2)
    if a.button("Aprovar notas", key=f"{chave}-aprovar", type="primary", icon=":material/thumb_up:"):
        return {"acao": "aprovar", "professor": "professor(a) (UI)", "quando": agora()}
    if r.button("Rejeitar", key=f"{chave}-rejeitar", icon=":material/thumb_down:"):
        return {"acao": "rejeitar", "professor": "professor(a) (UI)", "quando": agora()}
    with st.expander("Editar notas antes de aprovar"):
        cols = st.columns(3, gap="small")
        novas = {c: cols[i % 3].number_input(c, 0, 200, int(n), step=40, key=f"{chave}-ed-{c}")
                 for i, (c, n) in enumerate(sorted(notas.items()))}
        if st.button("Salvar edição e retomar", key=f"{chave}-editar", icon=":material/edit:"):
            return {"acao": "editar", "notas": {c: n for c, n in novas.items() if n != notas.get(c)},
                    "professor": "professor(a) (UI)", "quando": agora()}
    return None


def ciclo_hitl(chave: str, apos) -> None:
    """Se houver interrupt pendente para `chave`, mostra controles e retoma com Command(resume=...)."""
    pend = st.session_state.pend.get(chave)
    if not pend:
        return
    dec = controles_hitl(chave, pend["valor"])
    if dec:
        registrar_hitl({"corr": "Corretor", "pedro": "Pedro Escolar"}.get(chave, "Assistente"), dec, pend["valor"])
        valores, intr, _ = executar(Command(resume=dec), pend["thread"], "Retomando com sua decisão…")
        st.session_state.pend[chave] = {"thread": pend["thread"], "valor": intr} if intr else None
        apos(valores)
        st.rerun()


aba_chat, aba_corr, aba_cop, aba_pedro, aba_bast = st.tabs(
    ["💬 Assistente", "📝 Corretor ENEM", ABA_COPILOTO, "🛒 Pedro Escolar", "🔎 Bastidores"], key="abas", on_change="rerun")

# ------------------------------------------------------------------ 1. assistente (supervisor)
SUGESTOES = {
    "Plano de aula BNCC": "Crie um plano de aula de matemática para o 6º ano sobre frações equivalentes, turma com um aluno com TEA",
    "Plano + compra BNCC": "Crie um plano de aula de matemática para o 6º ano sobre frações equivalentes e cote os "
                           "materiais necessários para 30 alunos, CEP 01310-100",
    "Corrigir redação": "Corrija esta redação",
    "Cotar kit de robótica": "Preciso comprar 8 kits de robótica para o 8º ano, orçamento de R$ 3.000, prazo máximo de 15 dias, entrega no CEP 01310-100",
}


def guardar_chat(valores: dict) -> None:
    if valores.get("resposta"):
        st.session_state.chat.append({"role": "assistant", "content": valores["resposta"],
                                      "estruturado": resultado_estruturado(valores) | {"pedido": valores.get("pedido", "")},
                                      "passos": st.session_state.ultima.get("passos", [])})


with aba_chat:
    st.caption("Escreva o pedido como falaria com a coordenação. O roteador decide qual agente atende.")
    st.markdown(vis.html_legenda_camadas(), unsafe_allow_html=True)
    cols = st.columns(len(SUGESTOES))
    sugerida = None
    CORES_SUG = ["#7C3AED", "#2563EB", "#E8590C", "#16A34A"]  # copiloto, plano+compra, corretor, pedro
    st.markdown("<style>" + "".join(
        f".st-key-sug{n} button{{background:{c};color:#fff;border:0;font-weight:600}}"
        f".st-key-sug{n} button:hover{{filter:brightness(1.12);color:#fff;border:0}}"
        for n, c in enumerate(CORES_SUG)) + "</style>", unsafe_allow_html=True)
    for n, (col, (rot, texto)) in enumerate(zip(cols, SUGESTOES.items())):
        if col.button(rot, key=f"sug{n}", width="stretch"):
            sugerida = texto
    for i, m in enumerate(st.session_state.chat):
        with st.chat_message(m["role"], avatar="🧑‍🏫" if m["role"] == "user" else "🍎"):
            if m.get("passos"):
                st.markdown(html_timeline(m["passos"]).split("</div>")[0] + "</div>", unsafe_allow_html=True)
            if m["role"] == "user" or not mostrar_resultado_chat(m, i):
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
# R08 é a amostra padrão: nas rodadas com Gemini os dois avaliadores divergem em C2/C3 (R01 sai 1000 sem divergência).
AMOSTRA_PADRAO = next((i for i, k in enumerate(AMOSTRAS) if k.startswith(os.getenv("AULA_VIVA_AMOSTRA", "R08"))), 0)


def guardar_corr(valores: dict) -> None:
    st.session_state.corr = {"correcao": valores.get("correcao") or {}, "resposta": valores.get("resposta", "")}


with aba_corr:
    esq, dir_ = st.columns([3, 2], gap="large")
    with esq:
        origem = st.radio("Redação", ["Amostra sintética", "Colar texto"], horizontal=True, key="corr-origem")
        if origem == "Amostra sintética":
            escolha = st.selectbox("Amostra", list(AMOSTRAS), index=AMOSTRA_PADRAO, key="corr-amostra")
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
            st.session_state.corr_extra = st.session_state.ultima.get("extras") or {}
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
        v = pend["valor"]
        ex = st.session_state.corr_extra
        linhas = vis.dados_competencias(ex.get("rodadas") or [])
        st.divider()
        g, h = st.columns([3, 2], gap="large")
        with g:
            painel_notas(linhas, v["total_proposto"], "proposta do consenso")
        with h:
            ciclo_hitl("corr", guardar_corr)
            painel_auditor(vis.checklist_auditor(
                notas=v["notas_propostas"], total=v["total_proposto"], achados=v.get("achados_auditor", []),
                linhas=linhas, devolutiva=None, decisao=None, pendente=True))
        log_hitl()
    elif corr:
        linhas = vis.dados_competencias(corr.get("consenso_rodadas") or [])
        st.divider()
        g, h = st.columns([3, 2], gap="large")
        with g:
            painel_notas(linhas, corr["total"],
                         "aprovada pelo(a) professor(a)" if corr.get("revisado_por_professor") else "nota do consenso")
        with h:
            painel_auditor(vis.checklist_auditor(
                notas=corr["notas"], total=corr["total"], achados=corr.get("auditoria") or [], linhas=linhas,
                devolutiva=corr.get("devolutiva", ""), decisao=corr.get("decisao_professor"), pendente=False,
                degradado=corr.get("degradado")))
            if corr.get("auditoria"):
                with st.expander("Achados do auditor (texto original)"):
                    for x in corr["auditoria"]:
                        st.write(f"- {x}")
        painel_devolutiva(corr.get("devolutiva", ""), corr["notas"], corr.get("justificativas") or {})
        log_hitl()

# ------------------------------------------------------------------ 3. copiloto
COR_NIVEL = {"fácil": "#2F6B4F", "médio": "#C98A12", "desafio": "#B8453A"}
ICONE_TIPO = {"múltipla escolha": "☑", "aberta": "✎", "prática": "✋"}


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
    st.markdown(html_cab_plano(p), unsafe_allow_html=True)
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
    st.caption("Compras da escola comparadas em código (preço, prazo, estoque, pedido mínimo), cada item ligado à "
               "habilidade BNCC do plano que o justifica. Acima de R$ 2.000 a coordenação aprova antes de fechar.")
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
DIAGRAMAS = {
    "Nível 1 · visão geral": ("nivel1_visao_geral_branco.png",
                              "o pedido passa pelos guardrails (vermelho), o roteador (âmbar) escolhe um agente (violeta), "
                              "que usa ferramentas (verde) e, quando a regra exige, para para um humano (ciano)."),
    "Nível 2 · por dentro dos subgrafos": ("nivel2_subgrafos_branco.png",
                                           "cada agente é um subgrafo com memória privada; só o resultado volta para a "
                                           "memória compartilhada do grafo pai."),
    "Nível 3 · fluxo de uma requisição": ("nivel3_fluxo_requisicao_branco.png",
                                          "o caminho passo a passo de uma correção, do texto colado até a devolutiva."),
}

with aba_bast:
    st.markdown("**Arquitetura do grafo**")
    nivel = st.selectbox("Diagrama", list(DIAGRAMAS), key="bast-nivel", label_visibility="collapsed")
    arq, sig = DIAGRAMAS[nivel]
    if (DOCS / "diagramas" / arq).exists():
        st.image(str(DOCS / "diagramas" / arq), width="stretch")
    nota_sig(sig + " Do macro (nível 1) ao micro (nível 3).")
    st.divider()
    st.markdown("**Double texting (R16) · servidor LangGraph Platform (R18)**")
    from aula_viva.double_texting import tabela_politica
    st.table([{"Caso de uso": t["caso"], "multitask_strategy (API)": t["multitask_strategy"],
               "Política do app": t["politica_app"], "Por quê": t["justificativa"]} for t in tabela_politica()])
    nota_sig("fonte única: `aula_viva/double_texting.py::POLITICA_DOUBLE_TEXTING`; todo run criado via "
             "langgraph_sdk usa `**kwargs_run(caso)`. Ao vivo sem Gemini: `./project.sh start-demo` (dummy + nó lento).")
    import json as _json
    import subprocess as _sp
    import sys as _sys
    import urllib.request as _url
    try:
        _url.urlopen("http://127.0.0.1:2024/ok", timeout=1)
        servidor_on = True
    except Exception:
        servidor_on = False
    c1, c2 = st.columns([1, 2])
    c1.link_button("Abrir /docs (OpenAPI)", "http://127.0.0.1:2024/docs", icon=":material/api:",
                   disabled=not servidor_on)
    c2.caption("Servidor `langgraph dev` ativo em :2024." if servidor_on else
               "Servidor parado — rode `./project.sh start-demo` para a demo ao vivo; abaixo, a última evidência.")
    if st.button("Rodar demo de double texting (SDK)", icon=":material/bolt:", disabled=not servidor_on,
                 key="bast-dt-demo"):
        with st.spinner("Enviando 2 pedidos na mesma thread para cada estratégia…"):
            out = _sp.run([_sys.executable, str(RAIZ / "scripts" / "double_texting_real.py"), "--video"],
                          capture_output=True, text=True, encoding="utf-8", timeout=180, cwd=RAIZ)
        st.code((out.stdout or out.stderr)[-3000:], language="text")
    ev = DOCS / "evidencias" / "double_texting_dummy.json"
    if ev.exists():
        dados_ev = _json.loads(ev.read_text(encoding="utf-8"))
        st.table([{"caso": c["caso"], "multitask_strategy": c["multitask_strategy"],
                   "2º pedido": str(c["http_pedido2"]), "run 1": c["run1"], "run 2": c["run2"],
                   "runs na thread": c["runs_na_thread"]} for c in dados_ev.get("casos", [])])
        nota_sig("última execução gravada em `docs/evidencias/double_texting_dummy.json`: reject → 409, "
                 "enqueue → 2 runs, interrupt → 1º interrompido, rollback → 1º apagado.")
    st.divider()
    st.markdown("**Última execução**")
    ult = st.session_state.ultima
    if ult.get("nos") or ult.get("passos"):
        nos = ult.get("nos", [])
        m = st.columns(5)
        m[0].metric("Nós executados", len(nos), border=True)
        m[1].metric("Tempo total", f"{ult.get('total_ms', 0) / 1000:.1f} s".replace(".", ","), border=True)
        m[2].metric("Chamadas LLM", ult.get("llm", 0), border=True,
                    help="0 no modo local: as respostas vêm das regras determinísticas.")
        m[3].metric("Retries do watchdog", ult.get("retries", 0), border=True)
        m[4].metric("Revisão humana", "sim" if ult.get("hitl") else "não", border=True)
        st.caption(f"Thread `{ult['thread']}` · {ult.get('quando', '')}")
        st.markdown(vis.html_legenda_camadas(), unsafe_allow_html=True)
        st.markdown(vis.html_timeline_vertical(nos, rotulo), unsafe_allow_html=True)
        nota_sig("cada linha é um nó do grafo na ordem em que rodou; recuadas = nós dentro de um subgrafo. A barra "
                 "compara a duração dos nós (a mais longa enche a linha); ×10 = executados em paralelo. "
                 "✓ concluído, ⏸ pausado esperando um humano.")
        with st.expander("Trajetória registrada no estado"):
            st.caption(" → ".join(ult.get("trajetoria", [])))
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
        with st.expander("Kanban da rubrica (R1–R29)", icon=":material/view_kanban:"):
            st.image(str(DOCS / "kanban_rubrica.png"), width="stretch")
            nota_sig("uma coluna por etapa do enunciado; cada cartão diz como o requisito foi implementado e onde está a evidência.")
