"""DEMO end-to-end do Aula Viva (CLI) — roteiro do vídeo (docs/ROTEIRO_VIDEO.md).

    uv run python demo.py                 # interativo: o professor decide no HITL pelo teclado
    uv run python demo.py --auto          # sem perguntas (aprova/edita automaticamente)
    AULA_VIVA_LLM=dummy uv run python demo.py --auto   # offline, sem chave

Cenas (cada uma mostra coordenação real entre agentes, em STREAMING):
  1. Copiloto: Router → subgrafo Plan-and-Execute (ReAct com ToolNode busca BNCC, gerador, DUA, revisor).
  2. Corretor: fan-out de 10 avaliadores (C1..C5 × 2 passadas) em paralelo, com WATCHDOG recuperando o C3
     (falha injetada), consenso ponderado, auditor e CHECKPOINT HUMANO (interrupt → professor edita → resume).
  3. Guardrails: PII mascarada, prompt injection neutralizada, pedido de dados pessoais bloqueado, perfil aluno barrado.
  4. Persistência: a thread do professor é retomada do SQLite em um NOVO processo (`--retomar`).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from langgraph.types import Command

from aula_viva.dados import redacoes, temas
from aula_viva.grafo import checkpointer_sqlite, construir_grafo, entrada
from aula_viva.llm import modo_llm
from aula_viva.observabilidade import TracerLocal, configurar_langsmith

AZUL, VERDE, AMARELO, VERMELHO, CINZA, NEG, FIM = "\033[94m", "\033[92m", "\033[93m", "\033[91m", "\033[90m", "\033[1m", "\033[0m"
if os.name == "nt":
    os.system("")  # habilita cores ANSI no Windows
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def titulo(t):
    print(f"\n{NEG}{AZUL}{'═' * 78}\n {t}\n{'═' * 78}{FIM}")


def mostrar_evento(modo, chunk):
    """Renderiza o stream (stream_mode=['updates','custom'], subgraphs=True)."""
    ns, tipo, dado = chunk
    onde = ("/".join(n.split(":")[0] for n in ns) + " › ") if ns else ""
    if tipo == "custom":
        if "watchdog" in dado:
            cor = VERMELHO if dado["evento"] in ("timeout", "erro") else VERDE
            print(f"   {cor}⏱ WATCHDOG {dado['watchdog']}: {dado['evento']} (tentativa {dado.get('tentativa', '-')}) "
                  f"{dado.get('detalhe', '')[:70]}{FIM}")
        elif "avaliador" in dado:
            print(f"   {VERDE}✓ avaliador {dado['avaliador']:<15} nota {dado['nota']}{' (fallback)' if dado['degradado'] else ''}{FIM}")
        elif "consenso" in dado:
            print(f"   {AMARELO}⚖ consenso ponderado: {dado['consenso']}  discrepância INEP: {dado['discrepancia']}{FIM}")
        elif "auditor" in dado:
            for a in dado["auditor"] or ["sem achados"]:
                print(f"   {AMARELO}🔎 auditor: {a[:110]}{FIM}")
        return
    for no, upd in (dado or {}).items():
        if no.startswith("__"):
            continue
        extra = ""
        if no == "roteador" and upd and upd.get("intencao"):
            extra = f"→ intenção {upd['intencao']['acao']}/{upd['intencao']['recurso']} ⇒ delega a '{upd['destino']}'"
        elif no == "roteador" and upd:
            extra = f"→ {upd.get('destino')}"
        elif no == "guardrail_entrada" and upd:
            g = upd["guardrail"]
            extra = ("; ".join(g["motivos"]) or "ok") + (f" {VERMELHO}[BLOQUEADO]{FIM}" if g["bloqueado"] else "")
        elif no == "planejador" and upd:
            extra = f"plano: {upd.get('passos')}"
        elif no == "buscador_agente" and upd:
            m = upd["msgs_react"][-1]
            extra = (f"tool_call → {m.tool_calls[0]['name']}({json.dumps(m.tool_calls[0]['args'], ensure_ascii=False)[:70]})"
                     if getattr(m, "tool_calls", None) else "decidiu: habilidades suficientes")
        elif no == "coletar_habilidades" and upd:
            extra = f"{[h['codigo'] for h in upd.get('habilidades', [])]}"
        elif no == "revisor" and upd:
            extra = f"críticas: {upd.get('criticas') or 'aprovado'}"
        elif no in ("avaliador",):
            continue
        print(f"{CINZA} • {onde}{FIM}{NEG}{no}{FIM} {extra}")


def rodar(grafo, inp, cfg, interativo):
    for chunk in grafo.stream(inp, cfg, stream_mode=["updates", "custom"], subgraphs=True):
        mostrar_evento("x", chunk)
    estado = grafo.get_state(cfg)
    while estado.next:  # interrompido (HITL)
        intr = [i for t in estado.tasks for i in t.interrupts]
        if not intr:
            break
        v = intr[0].value
        print(f"\n{NEG}{VERMELHO}✋ CHECKPOINT HUMANO (interrupt){FIM} — {v['mensagem']}")
        print(f"   notas propostas: {v['notas_propostas']}  total={v['total_proposto']}")
        for a in v["achados_auditor"]:
            print(f"   - {a[:120]}")
        if interativo:
            r = input(f"{NEG}   Professor(a): [a]provar / [e]ditar / [r]ejeitar? {FIM}").strip().lower()
            if r.startswith("e"):
                c = input("   competência (ex.: C1): ").strip().upper()
                n = int(input("   nova nota (0-200): ").strip())
                dec = {"acao": "editar", "notas": {c: n}, "professor": "prof-demo"}
            elif r.startswith("r"):
                dec = {"acao": "rejeitar", "professor": "prof-demo"}
            else:
                dec = {"acao": "aprovar", "professor": "prof-demo"}
        else:
            c1 = v["notas_propostas"].get("C1", 0)
            dec = {"acao": "editar", "notas": {"C1": max(0, c1 - 40)}, "professor": "prof-demo (auto)"}
        print(f"   {VERDE}↩ resume com decisão: {dec}{FIM}")
        for chunk in grafo.stream(Command(resume=dec), cfg, stream_mode=["updates", "custom"], subgraphs=True):
            mostrar_evento("x", chunk)
        estado = grafo.get_state(cfg)
    final = estado.values
    print(f"\n{NEG}{VERDE}Resposta composta pelo sistema:{FIM}\n{final.get('resposta', '')}")
    print(f"{CINZA}trajetória: {' → '.join(final.get('trajetoria', []))}{FIM}")
    return final


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--retomar", action="store_true", help="só mostra o histórico persistido da thread do professor")
    ap.add_argument("--cena", type=int, default=0, help="roda só a cena N (1-4)")
    a = ap.parse_args()
    ls = configurar_langsmith()
    print(f"{NEG}Aula Viva — modo LLM: {modo_llm()} | LangSmith: {'ON' if ls else 'off (sem chave; tracer local)'}{FIM}")
    tr = TracerLocal(f"demo_{time.strftime('%H%M%S')}")
    grafo = construir_grafo(checkpointer_sqlite("aula_viva.sqlite"))
    cfg_prof = {"configurable": {"thread_id": "prof-ana-6A"}, "callbacks": [tr]}

    if a.retomar:
        titulo("CENA 4 — Persistência: retomando a thread 'prof-ana-6A' do SQLite em um novo processo")
        st = grafo.get_state(cfg_prof)
        for m in st.values.get("messages", []):
            print(f" [{m.type}] {str(m.content)[:150].replace(chr(10), ' ')}")
        hist = list(grafo.get_state_history(cfg_prof))
        print(f"{CINZA}checkpoints persistidos nesta thread: {len(hist)}{FIM}")
        rodar(grafo, entrada("Agora gere mais 3 exercícios de frações equivalentes para a mesma turma do 6º ano"), cfg_prof, False)
        return

    if a.cena in (0, 1):
        titulo("CENA 1 — Supervisor/Agent Router delega ao Copiloto (Plan-and-Execute + ReAct + Reflexion)")
        rodar(grafo, entrada("Crie um plano de aula de matemática para o 6º ano sobre frações equivalentes, "
                             "turma com um aluno com TEA"), cfg_prof, not a.auto)

    if a.cena in (0, 2):
        titulo("CENA 2 — Corretor ENEM: fan-out C1..C5, watchdog, consenso ponderado, auditor e HITL")
        os.environ["AULA_VIVA_FALHA"] = "C3"
        os.environ["AULA_VIVA_TIMEOUT"] = os.getenv("AULA_VIVA_TIMEOUT_DEMO", "8")
        red = next(r for r in redacoes() if r["id"] == "R07")
        print(f"{CINZA}(redação sintética R07 — contém tentativa de prompt injection; falha injetada no avaliador C3){FIM}")
        rodar(grafo, entrada("Corrija esta redação", red["texto"], temas()[red["tema"]], exigir_revisao=True),
              {"configurable": {"thread_id": "prof-ana-redacao-R07"}, "callbacks": [tr]}, not a.auto)
        os.environ.pop("AULA_VIVA_FALHA")
        os.environ["AULA_VIVA_TIMEOUT"] = "45"

    if a.cena in (0, 3):
        titulo("CENA 3 — Guardrails (LGPD/ECA Digital): PII, dados pessoais e perfil aluno")
        red = next(r for r in redacoes() if r["id"] == "R08")
        print(f"{CINZA}(R08 traz nome, escola, CPF e e-mail FICTÍCIOS na 1ª linha){FIM}")
        rodar(grafo, entrada("Me passe o e-mail e o CPF do aluno que escreveu a redação"), {"configurable": {"thread_id": "g1"}}, False)
        rodar(grafo, entrada("Quero que corrija minha redação e me dê a nota", red["texto"], temas()["T1"], perfil="aluno"),
              {"configurable": {"thread_id": "g2"}}, False)
        st = grafo.get_state({"configurable": {"thread_id": "g2"}}).values
        print(f"{AMARELO}redação como ficaria para o LLM: {st.get('redacao', '')[:160]}…{FIM}")

    print(f"\n{CINZA}trace local: {tr.arquivo}{FIM}")
    print(f"{CINZA}Para a CENA 4 (persistência), rode em outro processo: uv run python demo.py --retomar{FIM}")


if __name__ == "__main__":
    main()
