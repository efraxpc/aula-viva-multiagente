"""Troca A2A (R12) — convenções do protocolo Agent2Agent como no notebook da Aula 4:
Agent Card publicado, descoberta por tag/skill, Task com ciclo de estados
submitted → working → input-required → completed/failed e histórico de transições, execução ASSÍNCRONA.

Cenário: o agente "PlataformaEscolar" (sistema da escola/AVA) descobre o CorretorENEM pelo Agent Card,
envia uma Task assíncrona com a redação, consulta o status; quando o Corretor precisa do professor (HITL)
a Task vai para `input-required`; a plataforma devolve a decisão do professor e a Task conclui.
O mesmo card é servido via HTTP em /.well-known/agent.json pelo deploy `langgraph dev` (aula_viva/webapp.py).
"""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Literal, Optional

from langgraph.types import Command
from pydantic import BaseModel, Field

Estado = Literal["submitted", "working", "input-required", "completed", "failed", "canceled"]


class AgentCapabilities(BaseModel):
    streaming: bool = True
    pushNotifications: bool = False
    stateTransitionHistory: bool = True


class AgentAuthentication(BaseModel):
    schemes: list[Literal["bearer", "apiKey", "oauth2"]]


class AgentSkill(BaseModel):
    id: str
    name: str
    description: str
    tags: list[str]
    examples: list[str]
    inputModes: list[str] = Field(default_factory=lambda: ["application/json"])
    outputModes: list[str] = Field(default_factory=lambda: ["application/json"])


class AgentCard(BaseModel):
    """Manifesto JSON publicado por um agente compatível com A2A."""
    name: str
    description: str
    url: str
    version: str = "1.0.0"
    protocolVersion: str = "0.3.0"
    capabilities: AgentCapabilities = Field(default_factory=AgentCapabilities)
    authentication: AgentAuthentication
    defaultInputModes: list[str] = Field(default_factory=lambda: ["application/json", "text/plain"])
    defaultOutputModes: list[str] = Field(default_factory=lambda: ["application/json"])
    skills: list[AgentSkill]


class StateTransition(BaseModel):
    from_state: str
    to_state: str
    note: str
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class A2ATask(BaseModel):
    task_id: str = Field(default_factory=lambda: f"task-{uuid.uuid4().hex[:8]}")
    context_id: str = Field(default_factory=lambda: f"ctx-{uuid.uuid4().hex[:6]}")
    sender: str
    recipient: str
    skill_id: str
    status: Estado = "submitted"
    payload: dict = Field(default_factory=dict)
    clarification_prompt: Optional[dict] = None
    result: Optional[dict] = None
    history: list[StateTransition] = Field(default_factory=list)

    def transition(self, novo: Estado, nota: str):
        self.history.append(StateTransition(from_state=self.status, to_state=novo, note=nota))
        self.status = novo


CARD_CORRETOR = AgentCard(
    name="CorretorENEM",
    description=("Pré-corrige redações no modelo ENEM pelas 5 competências da Cartilha do Participante INEP 2025, "
                 "com duas avaliações independentes, consenso ponderado, auditor e revisão do professor em discrepância."),
    url="http://127.0.0.1:2024/a2a",
    authentication=AgentAuthentication(schemes=["bearer"]),
    skills=[AgentSkill(
        id="corrigir_redacao_enem", name="Correção de redação ENEM (C1–C5)",
        description="Recebe {redacao, tema} e devolve RelatorioCorrecao (notas C1–C5, total, devolutiva, auditoria). "
                    "Pode pedir input-required quando a regra de discrepância INEP exige o professor.",
        tags=["educacao", "redacao", "enem", "avaliacao"],
        examples=['{"tema": "Desafios para combater a desinformação entre jovens no Brasil", "redacao": "..."}'])],
)

CARD_COPILOTO = AgentCard(
    name="CopilotoProfessor",
    description="Gera planos de aula alinhados a habilidades BNCC (códigos validados) com adaptações DUA.",
    url="http://127.0.0.1:2024/a2a",
    authentication=AgentAuthentication(schemes=["bearer"]),
    skills=[AgentSkill(id="planejar_aula", name="Plano de aula BNCC", description="Pedido em linguagem natural → PlanoDeAula.",
                       tags=["educacao", "bncc", "planejamento"], examples=["Plano de frações para o 6º ano com aluno com TEA"])],
)


class RegistroA2A:
    """Catálogo de descoberta (Discovery) + roteamento de Tasks para handlers assíncronos."""

    def __init__(self):
        self.cards: dict[str, AgentCard] = {}
        self.handlers: dict[str, Callable] = {}
        self.tasks: dict[str, A2ATask] = {}

    def registrar(self, card: AgentCard, handler: Callable):
        self.cards[card.name] = card
        self.handlers[card.name] = handler

    def descobrir(self, tag: str) -> list[AgentCard]:
        return [c for c in self.cards.values() if any(tag in s.tags for s in c.skills)]

    async def enviar(self, task: A2ATask) -> A2ATask:
        """tasks/send — retorna IMEDIATAMENTE (submitted) e processa em background."""
        self.tasks[task.task_id] = task
        if task.recipient not in self.handlers:
            task.transition("failed", f"agente {task.recipient} não registrado")
            return task
        asyncio.create_task(self.handlers[task.recipient](task))
        return task

    def consultar(self, task_id: str) -> A2ATask:
        """tasks/get — polling de status."""
        return self.tasks[task_id]

    async def responder(self, task_id: str, resposta: dict) -> A2ATask:
        """Continuação multi-turno de uma Task em input-required (mesmo task_id)."""
        task = self.tasks[task_id]
        task.payload["resume"] = resposta
        asyncio.create_task(self.handlers[task.recipient](task))
        return task


def criar_handler_corretor(grafo):
    """Adapta o grafo LangGraph (com checkpointer) ao contrato A2A. thread_id = task_id."""

    async def handler(task: A2ATask):
        cfg = {"configurable": {"thread_id": task.task_id}}
        try:
            if "resume" in task.payload:
                task.transition("working", "retomando com a decisão do professor")
                out = await asyncio.to_thread(grafo.invoke, Command(resume=task.payload.pop("resume")), cfg)
            else:
                task.transition("working", "avaliadores C1–C5 em execução")
                from .grafo import entrada
                out = await asyncio.to_thread(grafo.invoke, entrada("Corrija esta redação", task.payload["redacao"],
                                                                    task.payload.get("tema", "")), cfg)
            if "__interrupt__" in out:
                task.clarification_prompt = out["__interrupt__"][0].value
                task.transition("input-required", "discrepância/auditor: aguardando professor")
                return
            task.result = out["correcao"]
            task.transition("completed", f"nota proposta {out['correcao']['total']}")
        except Exception as e:  # noqa: BLE001
            task.transition("failed", f"{type(e).__name__}: {e}"[:200])

    return handler


def exportar_cards(pasta: str | Path):
    p = Path(pasta)
    p.mkdir(parents=True, exist_ok=True)
    (p / "agent-card-corretor.json").write_text(json.dumps(CARD_CORRETOR.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")
    (p / "agent-card-copiloto.json").write_text(json.dumps(CARD_COPILOTO.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")
