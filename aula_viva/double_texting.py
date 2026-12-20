"""Double-texting / multitarefa (R16) — mesmo controlador do notebook da Aula 5, adaptado ao domínio.

Estratégias genéricas: reject (recusa se a thread está ocupada), enqueue (lock FIFO por thread),
interrupt (cancela a execução ativa e processa a nova).

POLÍTICA DO AULA VIVA (escolhida e justificada no relatório):
  • Mesma redação reenviada na mesma thread (hash SHA-256 do texto normalizado) → REJECT idempotente:
    devolve a correção já existente/em andamento em vez de gastar 12 chamadas LLM e gerar uma 2ª nota
    potencialmente diferente para o mesmo texto (o que seria injusto com o aluno).
  • Pedido diferente enquanto a thread está ocupada → ENQUEUE (o professor não perde o pedido e o estado
    da correção em curso não é corrompido; HITL pendente não pode ser atropelado).
  • INTERRUPT é evitado na correção (cancelaria avaliadores no meio do fan-out) — só para o Copiloto.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import time
from dataclasses import dataclass
from typing import Awaitable, Callable, Literal

from .dados import normalizar

Estrategia = Literal["reject", "enqueue", "interrupt", "aula_viva"]
EstrategiaPlataforma = Literal["reject", "enqueue", "interrupt", "rollback"]   # valores de `multitask_strategy`


# ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
# R16 — ESTRATÉGIA EXPLÍCITA DE DOUBLE TEXTING POR CASO DE USO (configuração documentada, fonte única)
# Usada em TODA chamada ao servidor LangGraph Platform (`multitask_strategy=...`, ver `kwargs_run`) e pela
# política da aplicação (`ControladorMultitarefa`, estratégia "aula_viva").
# ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class PoliticaDoubleTexting:
    caso: str
    plataforma: EstrategiaPlataforma      # enviado como multitask_strategy ao LangGraph Platform
    aplicacao: Estrategia                 # regra aplicada antes da API (ControladorMultitarefa)
    justificativa: str


POLITICA_DOUBLE_TEXTING: dict[str, PoliticaDoubleTexting] = {
    "corretor_hitl": PoliticaDoubleTexting(
        "Corretor ENEM (thread com HITL / nota em revisão)", "reject", "aula_viva",
        "Uma correção em curso ou pausada no interrupt do professor não pode ser atropelada: o 2º envio recebe "
        "HTTP 409 e a mesma redação reenviada devolve a correção existente (idempotência por hash)."),
    "assistente": PoliticaDoubleTexting(
        "Assistente / Copiloto (conversa do professor)", "enqueue", "enqueue",
        "Pedidos diferentes do professor não se perdem: entram na fila da thread e rodam em ordem, sem "
        "corromper o estado do pedido anterior."),
    "copiloto_correcao_rapida": PoliticaDoubleTexting(
        "Copiloto — professor corrige o próprio pedido (\"não, era 7º ano\")", "interrupt", "interrupt",
        "O pedido antigo ficou obsoleto: interrompe o run ativo (fica `interrupted` no histórico) e roda o novo."),
    "pedro_cotacao": PoliticaDoubleTexting(
        "Pedro Escolar — nova cotação antes de aprovar a compra", "rollback", "interrupt",
        "Uma cotação substituída não pode deixar rastro que confunda a aprovação da coordenação: o run antigo "
        "é cancelado E apagado da thread; só a cotação nova fica para aprovar."),
}


def estrategia_para(caso: str) -> EstrategiaPlataforma:
    """Estratégia da plataforma para um caso de uso (KeyError se o caso não foi declarado = falha explícita)."""
    return POLITICA_DOUBLE_TEXTING[caso].plataforma


def kwargs_run(caso: str) -> dict:
    """Argumentos extras de TODA criação de run via langgraph_sdk: `client.runs.create(..., **kwargs_run(caso))`."""
    return {"multitask_strategy": estrategia_para(caso)}


def tabela_politica() -> list[dict]:
    return [{"caso_id": k, "caso": p.caso, "multitask_strategy": p.plataforma, "politica_app": p.aplicacao,
             "justificativa": p.justificativa} for k, p in POLITICA_DOUBLE_TEXTING.items()]


def atraso_demo() -> float:
    """Nó lento configurável (AULA_VIVA_ATRASO_S): permite ver o double texting ao vivo em modo dummy, sem Gemini."""
    try:
        seg = float(os.getenv("AULA_VIVA_ATRASO_S", "0") or 0)
    except ValueError:
        seg = 0.0
    if seg > 0:
        time.sleep(seg)
    return seg


def hash_redacao(texto: str) -> str:
    return hashlib.sha256(" ".join(normalizar(texto).split()).encode()).hexdigest()[:16]


class ControladorMultitarefa:
    def __init__(self, executar: Callable[[str, dict], Awaitable[dict]]):
        self.executar = executar          # async (thread_id, pedido) -> resultado
        self.locks: dict[str, asyncio.Lock] = {}
        self.ativas: dict[str, asyncio.Task] = {}
        self.cache: dict[tuple[str, str], asyncio.Task] = {}
        self.log: list[str] = []

    def _log(self, msg: str):
        self.log.append(f"{time.strftime('%H:%M:%S')} {msg}")

    async def enviar(self, thread_id: str, pedido: dict, estrategia: Estrategia, rotulo: str = "") -> dict:
        ocupada = thread_id in self.ativas and not self.ativas[thread_id].done()
        if estrategia == "aula_viva" and pedido.get("redacao"):
            h = hash_redacao(pedido["redacao"])
            if (thread_id, h) in self.cache:
                self._log(f"[{rotulo}] REJECT idempotente: redação {h} já corrigida/em correção nesta thread")
                res = await self.cache[(thread_id, h)]
                return {"status": "rejected_duplicate", "rotulo": rotulo, "resultado": res}
            estrategia = "enqueue"
        elif estrategia == "aula_viva":
            estrategia = "enqueue"

        if estrategia == "reject" and ocupada:
            self._log(f"[{rotulo}] REJEITADO: thread {thread_id} ocupada")
            return {"status": "rejected", "rotulo": rotulo, "resultado": None}

        if estrategia == "interrupt" and ocupada:
            self._log(f"[{rotulo}] INTERRUPT: cancelando execução ativa")
            self.ativas[thread_id].cancel()
            try:
                await self.ativas[thread_id]
            except asyncio.CancelledError:
                pass

        lock = self.locks.setdefault(thread_id, asyncio.Lock())
        if estrategia == "enqueue" and lock.locked():
            self._log(f"[{rotulo}] ENFILEIRADO atrás da execução em curso")

        async def _rodar():
            if estrategia == "interrupt":
                return await self.executar(thread_id, pedido)
            async with lock:
                return await self.executar(thread_id, pedido)

        task = asyncio.create_task(_rodar())
        self.ativas[thread_id] = task
        if pedido.get("redacao"):
            self.cache[(thread_id, hash_redacao(pedido["redacao"]))] = task
        try:
            res = await task
            self._log(f"[{rotulo}] concluído")
            return {"status": "completed", "rotulo": rotulo, "resultado": res}
        except asyncio.CancelledError:
            self._log(f"[{rotulo}] CANCELADO por interrupt")
            return {"status": "canceled", "rotulo": rotulo, "resultado": None}
