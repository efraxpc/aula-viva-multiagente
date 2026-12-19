"""Fábrica de LLM com modo *dummy* determinístico (exigência do enunciado: rodar sem credenciais).

AULA_VIVA_LLM = auto (padrão: Gemini se houver chave) | gemini | dummy
AULA_VIVA_MODELO        -> modelo "forte" (planejador, auditor)   padrão gemini-3.5-flash
AULA_VIVA_MODELO_RAPIDO -> modelo "rápido" (avaliadores C1..C5)  padrão gemini-3.5-flash-lite

Padrão do professor (Aula 1-7): um `llm` compartilhado + `llm.with_structured_output(Schema)`.
Aqui acrescentamos `estruturado()` que, no modo dummy, devolve um objeto calculado por regra
determinística — assim os testes (pytest) rodam offline e reprodutíveis.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Callable, TypeVar

from dotenv import load_dotenv
from pydantic import BaseModel

RAIZ = Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")
# chave pessoal fora do repositório (nunca versionada)
_HERMES_ENV = Path(os.path.expanduser("~")) / "AppData/Local/hermes/.env"
if _HERMES_ENV.exists():
    load_dotenv(_HERMES_ENV, override=False)
if os.getenv("GEMINI_API_KEY") and not os.getenv("GOOGLE_API_KEY"):
    os.environ["GOOGLE_API_KEY"] = os.environ["GEMINI_API_KEY"]

T = TypeVar("T", bound=BaseModel)


def modo_llm() -> str:
    modo = os.getenv("AULA_VIVA_LLM", "auto").lower()
    if modo == "auto":
        return "gemini" if os.getenv("GOOGLE_API_KEY") else "dummy"
    return modo


_cache: dict[str, Any] = {}


def obter_llm(rapido: bool = False):
    """Devolve um chat model LangChain ou None (modo dummy)."""
    if modo_llm() == "dummy":
        return None
    nome = (os.getenv("AULA_VIVA_MODELO_RAPIDO", "gemini-3.5-flash-lite") if rapido
            else os.getenv("AULA_VIVA_MODELO", "gemini-3.5-flash"))
    if nome not in _cache:
        from langchain_google_genai import ChatGoogleGenerativeAI
        _cache[nome] = ChatGoogleGenerativeAI(model=nome, temperature=0, max_retries=2, timeout=60)
    return _cache[nome]


def texto(msg: Any) -> str:
    """Extrai texto de um AIMessage. Gemini 3.x devolve `content` como LISTA de blocos
    (observado no teste inicial do modelo), então nunca usar `.content` cru."""
    if msg is None:
        return ""
    if hasattr(msg, "text") and not callable(getattr(msg, "text")):
        return msg.text or ""
    c = getattr(msg, "content", msg)
    if isinstance(c, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in c)
    return str(c)


def estruturado(schema: type[T], mensagens: list, fallback: Callable[[], T], rapido: bool = False) -> T:
    """`llm.with_structured_output(schema).invoke(mensagens)` ou o fallback determinístico no modo dummy."""
    llm = obter_llm(rapido)
    if llm is None:
        return fallback()
    return llm.with_structured_output(schema).invoke(mensagens)


def gerar_texto(mensagens: list, fallback: Callable[[], str], rapido: bool = False) -> str:
    llm = obter_llm(rapido)
    if llm is None:
        return fallback()
    return texto(llm.invoke(mensagens))
