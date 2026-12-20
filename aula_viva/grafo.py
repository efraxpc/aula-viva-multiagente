"""Grafo PAI do Aula Viva (R1–R4, R7, R8).

    START ─► higienizar (trim/RemoveMessage) ─► guardrail_entrada ─► roteador (Agent Router + whitelist)
          ─┬─► copiloto  (SUBGRAFO: Plan-and-Execute + ReAct + Reflexion) ─┬──────────────────────────┐
           │                                   (cotar_materiais) └─► materiais_do_plano ─┐         │
           ├─► pedro_escolar (SUBGRAFO: porte do Pedro — compras escolares, HITL) ◄──────┘         │
           │        └──────────────────────────────────────────────────────────────────────────────┤
           ├─► corretor  (SUBGRAFO: fan-out C1..C5, consenso, auditor, HITL) ──────────────────────┤─► responder ─► END
           └─► bloqueado ──────────────────────────────────────────────────────────────────────────┘

ORDEM FIXA DE CHAMADA (Aula 2): `guardrail_entrada` (máscara de PII) roda SEMPRE antes de qualquer nó que chame
LLM — as arestas START→higienizar→guardrail_entrada→roteador são fixas (sem condicional), e o roteador é o 1º
LLM. Teste: tests/test_aula_viva.py::test_ordem_fixa_pii_antes_de_qualquer_llm.

Classificação (R4): no topo é um ROUTER (uma decisão de LLM escolhe o caminho, com whitelist); dentro do
Corretor há uma CHAIN fixa (avaliar → consensuar → auditar → devolver) com paralelismo; o Copiloto contém um
AGENTE ReAct (loop com tools). Logo o sistema está no nível "Router que delega a agentes" do espectro.
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, trim_messages
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from aula_viva.double_texting import atraso_demo

from .copiloto import construir_copiloto
from .corretor import construir_corretor
from .estado import AulaVivaState
from .guardrails import AVISO_COMPRA, AVISO_IA, guardrail_entrada, guardrail_saida
from .pedro_escolar import construir_pedro_escolar, materiais_para_plano, renderizar_compra
from .router import extrair_intencao, rotear_v2

MAX_TOKENS_HISTORICO = 1200


def contar_tokens(msgs) -> int:
    """Contador aproximado (≈4 caracteres/token) — suficiente para a janela e sem dependências."""
    return sum(len(str(m.content)) // 4 + 4 for m in msgs)


def higienizar(state: AulaVivaState) -> dict:
    """R3: trimming por tokens + RemoveMessage. Mantém só as mensagens mais recentes que cabem na janela
    (começando por HumanMessage) e REMOVE de fato as antigas do checkpoint (não só do prompt)."""
    atraso_demo()   # R16: no lento opcional (AULA_VIVA_ATRASO_S) para demonstrar double texting sem Gemini
    msgs = state.get("messages") or []
    mantidas = trim_messages(msgs, max_tokens=MAX_TOKENS_HISTORICO, token_counter=contar_tokens,
                             strategy="last", start_on="human", include_system=True, allow_partial=False)
    ids_mantidos = {m.id for m in mantidas}
    remover = [RemoveMessage(id=m.id) for m in msgs if m.id not in ids_mantidos]
    return {"messages": remover, "trajetoria": ["__reset__", "higienizar"]}


def no_guardrail_entrada(state: AulaVivaState) -> dict:
    g = guardrail_entrada(state.get("pedido", ""), state.get("redacao"), state.get("perfil", "professor"))
    if state.get("pausado"):
        g["bloqueado"] = True
        g["motivos"] = g["motivos"] + ["thread pausada pelo professor (kill switch)"]
    upd = {"guardrail": g, "pedido": g["pedido_mascarado"], "trajetoria": ["guardrail_entrada"]}
    if state.get("redacao"):
        upd["redacao"] = g["redacao_mascarada"]
    return upd


def roteador(state: AulaVivaState) -> dict:
    if state["guardrail"]["bloqueado"]:
        return {"destino": "bloqueado", "trajetoria": ["roteador"]}
    pedido = state["pedido"]
    if state.get("redacao") and "redação" not in pedido.lower() and "redacao" not in pedido.lower():
        pedido += " (há uma redação anexada)"
    it = extrair_intencao(pedido)
    return {"intencao": it.model_dump(), "destino": rotear_v2(it), "trajetoria": ["roteador"]}


def bloqueado(state: AulaVivaState) -> dict:
    motivos = state["guardrail"]["motivos"] if state["guardrail"]["bloqueado"] else [
        f"pedido fora da whitelist de capacidades: {state.get('intencao')}"]
    return {"resposta": "Pedido não atendido pelo Aula Viva. Motivo(s): " + "; ".join(motivos),
            "trajetoria": ["bloqueado"]}


def materiais_do_plano(state: AulaVivaState) -> dict:
    """Fluxo entre agentes Copiloto → Pedro Escolar: o plano gerado vira um pedido de compra estruturado
    (chave compartilhada `pedido_compra`), quantidades calculadas em código pelo nº de alunos."""
    return {"pedido_compra": materiais_para_plano(state.get("pedido", ""), state.get("plano") or {}),
            "trajetoria": ["materiais_do_plano"]}


def apos_copiloto(state: AulaVivaState) -> str:
    return "materiais_do_plano" if (state.get("intencao") or {}).get("cotar_materiais") and state.get("plano", {}).get("titulo") \
        else "responder"


def responder(state: AulaVivaState) -> dict:
    """Compõe a resposta final a partir do resultado do especialista + guardrail de saída."""
    if state.get("destino") == "corretor" and state.get("correcao"):
        c = state["correcao"]
        linhas = [f"Nota proposta: {c['total']}/1000  " + "  ".join(f"{k}={v}" for k, v in c["notas"].items()),
                  "Auditoria: " + ("; ".join(c["auditoria"]) or "sem achados"),
                  f"Revisado por professor(a): {'sim' if c['revisado_por_professor'] else 'não'}",
                  "", c["devolutiva"]]
        texto = guardrail_saida("\n".join(linhas))
    elif state.get("destino") == "copiloto" and state.get("plano"):
        p = state["plano"]
        if "titulo" in p:
            ex = "\n".join(f"  {i + 1}. [{e['habilidade']}|{e['nivel']}] {e['enunciado']}" for i, e in enumerate(p["exercicios"]))
            ano = re.sub(r"\D", "", str(p["ano"])).lstrip("0") or str(p["ano"])
            texto = (f"{p['titulo']} — {p['componente']} {ano}º ano ({p['duracao_min']} min)\n"
                     f"Habilidades BNCC: {', '.join(p['habilidades'])}\nEtapas: " + " | ".join(p["etapas"]) +
                     f"\nExercícios:\n{ex}" + (f"\nAdaptações DUA: {'; '.join(p['adaptacoes_dua'])}" if p.get("adaptacoes_dua") else "")
                     + (f"\nPendências do revisor: {p['pendencias_revisor']}" if p.get("pendencias_revisor") else ""))
        else:
            texto = "Habilidades encontradas:\n" + "\n".join(p.get("consulta", []))
        texto = guardrail_saida(texto)
    elif state.get("destino") == "pedro_escolar" and state.get("compra"):
        texto = guardrail_saida(renderizar_compra(state["compra"]), AVISO_COMPRA)
    else:
        texto = state.get("resposta", "")
    if state.get("destino") == "copiloto" and state.get("compra"):   # plano + cotação dos materiais
        texto = texto + "\n\nMateriais necessários (cotação do Pedro Escolar):\n" + guardrail_saida(renderizar_compra(state["compra"]), AVISO_COMPRA)
    return {"resposta": texto, "messages": [AIMessage(content=texto)], "trajetoria": ["responder"]}


def resultado_estruturado(valores: dict) -> dict:
    """Saída do turno para interfaces: o agente que atendeu (`destino`) + o resultado ESTRUTURADO que o subgrafo
    devolveu à memória compartilhada (`correcao` / `plano` / `compra`) + o aviso do guardrail de saída.
    `resposta` (texto) continua sendo a versão para canais só-texto (CLI, A2A, LangGraph dev).
    `entrada()` zera essas chaves a cada turno, então nada de um turno anterior vaza para o atual."""
    destino = valores.get("destino") or ""
    r: dict = {"agente": destino, "resposta": valores.get("resposta", "")}
    if destino == "corretor" and valores.get("correcao"):
        r |= {"correcao": valores["correcao"], "aviso": AVISO_IA}
    elif destino == "copiloto" and valores.get("plano"):
        r |= {"plano": valores["plano"], "aviso": AVISO_IA}
        if valores.get("compra"):
            r |= {"compra": valores["compra"], "aviso_compra": AVISO_COMPRA}
    elif destino == "pedro_escolar" and valores.get("compra"):
        r |= {"compra": valores["compra"], "aviso": AVISO_COMPRA}
    else:
        r["agente"] = "bloqueado" if destino == "bloqueado" else "outro"   # a interface cai no texto (markdown)
    return r


def construir_grafo(checkpointer=None):
    g = StateGraph(AulaVivaState)
    g.add_node("higienizar", higienizar)
    g.add_node("guardrail_entrada", no_guardrail_entrada)
    g.add_node("roteador", roteador)
    g.add_node("copiloto", construir_copiloto())
    g.add_node("corretor", construir_corretor())
    g.add_node("pedro_escolar", construir_pedro_escolar())
    g.add_node("materiais_do_plano", materiais_do_plano)
    g.add_node("bloqueado", bloqueado)
    g.add_node("responder", responder)
    g.add_edge(START, "higienizar")
    g.add_edge("higienizar", "guardrail_entrada")
    g.add_edge("guardrail_entrada", "roteador")
    g.add_conditional_edges("roteador", lambda s: s["destino"],
                            {"copiloto": "copiloto", "corretor": "corretor", "pedro_escolar": "pedro_escolar",
                             "bloqueado": "bloqueado"})
    g.add_conditional_edges("copiloto", apos_copiloto, {"materiais_do_plano": "materiais_do_plano", "responder": "responder"})
    g.add_edge("materiais_do_plano", "pedro_escolar")
    for n in ("pedro_escolar", "corretor", "bloqueado"):
        g.add_edge(n, "responder")
    g.add_edge("responder", END)
    return g.compile(checkpointer=checkpointer)


def checkpointer_sqlite(caminho: str | Path = "aula_viva.sqlite"):
    """R2: persistência real entre processos (thread_id = professor/turma)."""
    from langgraph.checkpoint.sqlite import SqliteSaver
    return SqliteSaver(sqlite3.connect(str(caminho), check_same_thread=False))


def entrada(pedido: str, redacao: str | None = None, tema: str | None = None, perfil: str = "professor",
            exigir_revisao: bool = False) -> dict:
    d = {"messages": [HumanMessage(content=pedido)], "pedido": pedido, "perfil": perfil,
         "redacao": redacao or "", "tema": tema or "", "plano": {}, "correcao": {}, "intencao": {},
         "compra": {}, "pedido_compra": {},
         "exigir_revisao": exigir_revisao}
    return d


def pausar_thread(grafo, config, pausado: bool = True):
    """Kill switch do professor (Aula 5): a próxima execução da thread é bloqueada no guardrail."""
    grafo.update_state(config, {"pausado": pausado})


__all__ = ["construir_grafo", "checkpointer_sqlite", "entrada", "pausar_thread", "resultado_estruturado", "MemorySaver", "json"]
