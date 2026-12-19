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
import time
from typing import Awaitable, Callable, Literal

from .dados import normalizar

Estrategia = Literal["reject", "enqueue", "interrupt", "aula_viva"]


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
