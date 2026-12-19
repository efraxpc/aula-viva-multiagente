"""Observabilidade (R19/R23).

1) LangSmith: se LANGSMITH_API_KEY existir, liga LANGSMITH_TRACING=true no projeto `aula-viva` — todo
   invoke/stream do LangGraph é rastreado automaticamente (sem mudar código).
2) Tracer local (sempre ativo nos scripts): um BaseCallbackHandler que grava cada run (grafo, nó, LLM, tool)
   em traces/<nome>.jsonl com run_id, parent_run_id, nome, duração, entradas/saídas truncadas e erro.
   É o mesmo modelo de dados de um trace LangSmith (árvore de runs), útil sem chave e para anexar no relatório.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

RAIZ = Path(__file__).resolve().parent.parent
PASTA_TRACES = RAIZ / "traces"


def configurar_langsmith(projeto: str = "aula-viva") -> bool:
    if os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY"):
        os.environ.setdefault("LANGSMITH_TRACING", "true")
        os.environ.setdefault("LANGSMITH_PROJECT", projeto)
        return True
    os.environ["LANGSMITH_TRACING"] = "false"
    return False


def _curto(x: Any, n: int = 600) -> Any:
    try:
        s = json.dumps(x, ensure_ascii=False, default=str)
    except Exception:
        s = str(x)
    return s if len(s) <= n else s[:n] + f"…(+{len(s) - n})"


class TracerLocal(BaseCallbackHandler):
    """Grava a árvore de runs em JSONL (equivalente local a um trace do LangSmith)."""

    raise_error = False

    def __init__(self, nome: str):
        PASTA_TRACES.mkdir(exist_ok=True)
        self.arquivo = PASTA_TRACES / f"{nome}.jsonl"
        self.arquivo.write_text("", encoding="utf-8")
        self.inicio: dict[UUID, tuple[float, str, Any, UUID | None, str]] = {}

    def _abrir(self, run_id, parent_run_id, nome, tipo, entrada):
        self.inicio[run_id] = (time.time(), nome, entrada, parent_run_id, tipo)

    def _fechar(self, run_id, saida=None, erro=None, extra=None):
        t0, nome, entrada, pai, tipo = self.inicio.pop(run_id, (time.time(), "?", None, None, "?"))
        reg = {"run_id": str(run_id), "parent_run_id": str(pai) if pai else None, "tipo": tipo, "nome": nome,
               "duracao_s": round(time.time() - t0, 3), "entrada": _curto(entrada), "saida": _curto(saida),
               "erro": erro, "ts": time.strftime("%Y-%m-%dT%H:%M:%S")} | (extra or {})
        with self.arquivo.open("a", encoding="utf-8") as f:
            f.write(json.dumps(reg, ensure_ascii=False) + "\n")

    # chains = grafo, subgrafos e nós
    def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, **kw):
        nome = kw.get("name") or (serialized or {}).get("name") or "chain"
        self._abrir(run_id, parent_run_id, nome, "chain", inputs)

    def on_chain_end(self, outputs, *, run_id, **kw):
        self._fechar(run_id, outputs)

    def on_chain_error(self, error, *, run_id, **kw):
        if type(error).__name__ in ("GraphInterrupt", "ParentCommand"):  # controle de fluxo, não erro
            self._fechar(run_id, saida={"interrupt": str(error)[:300]})
            return
        self._fechar(run_id, erro=f"{type(error).__name__}: {error}"[:500])

    def on_chat_model_start(self, serialized, messages, *, run_id, parent_run_id=None, **kw):
        nome = (kw.get("metadata") or {}).get("ls_model_name") or kw.get("name") or "chat_model"
        self._abrir(run_id, parent_run_id, nome, "llm", [[getattr(m, "content", m) for m in ms] for ms in messages])

    def on_llm_end(self, response, *, run_id, **kw):
        try:
            g = response.generations[0][0]
            saida = {"content": getattr(g.message, "content", g.text),
                     "tool_calls": getattr(g.message, "tool_calls", None),
                     "usage": getattr(g.message, "usage_metadata", None)}
        except Exception:
            saida = str(response)
        self._fechar(run_id, saida, extra={"usage": saida.get("usage") if isinstance(saida, dict) else None})

    def on_llm_error(self, error, *, run_id, **kw):
        self._fechar(run_id, erro=f"{type(error).__name__}: {error}"[:500])

    def on_tool_start(self, serialized, input_str, *, run_id, parent_run_id=None, **kw):
        self._abrir(run_id, parent_run_id, (serialized or {}).get("name", "tool"), "tool", input_str)

    def on_tool_end(self, output, *, run_id, **kw):
        self._fechar(run_id, getattr(output, "content", output))

    def on_tool_error(self, error, *, run_id, **kw):
        self._fechar(run_id, erro=f"{type(error).__name__}: {error}"[:500])


def resumo_trace(caminho: str | Path) -> dict:
    regs = [json.loads(l) for l in Path(caminho).read_text(encoding="utf-8").splitlines() if l.strip()]
    llm = [r for r in regs if r["tipo"] == "llm"]
    tokens = 0
    for r in llm:
        tokens += (r.get("usage") or {}).get("total_tokens", 0)
    return {"runs": len(regs), "chamadas_llm": len(llm), "tools": sum(r["tipo"] == "tool" for r in regs),
            "erros": [f"{r['nome']}: {r['erro']}" for r in regs if r["erro"]], "tokens": tokens,
            "latencia_llm_s": round(sum(r["duracao_s"] for r in llm), 2)}
