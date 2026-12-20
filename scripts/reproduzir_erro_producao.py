"""R23 — reproduz no LangSmith o erro real de produção (contextvars perdidos no watchdog), ANTES e DEPOIS.

ANTES  = código do commit e9be85f (versão com o bug), num git worktree separado:
    git worktree add ../_wt_aula_viva_e9be85f e9be85f && cp .env ../_wt_aula_viva_e9be85f/
    uv run python scripts/reproduzir_erro_producao.py --raiz ../_wt_aula_viva_e9be85f --rotulo ANTES-e9be85f
DEPOIS = código atual (com `contextvars.copy_context().run` no `executar_com_watchdog`):
    uv run python scripts/reproduzir_erro_producao.py --raiz . --rotulo DEPOIS-HEAD

Mesmo caso nos dois: correção da redação R07, Gemini real, HITL aprovado automaticamente.
Grava os IDs dos runs raiz em docs/evidencias/erro_producao/langsmith_<rotulo>.json; depois
`scripts/langsmith_erro_evidencia.py` lê as árvores pela API, conta as chamadas de LLM e desenha o PNG.
"""
import argparse
import json
import os
import pathlib
import sys
import time
import uuid

ap = argparse.ArgumentParser()
ap.add_argument("--raiz", required=True)
ap.add_argument("--rotulo", required=True)
ap.add_argument("--redacao", default="R07")
args = ap.parse_args()

REPO = pathlib.Path(__file__).resolve().parent.parent
raiz = pathlib.Path(args.raiz).resolve()
sys.path.insert(0, str(raiz))          # importa o aula_viva da versão escolhida (worktree antigo ou HEAD)

os.environ.setdefault("LANGSMITH_PROJECT", "aula-viva")
os.environ["LANGSMITH_TRACING"] = "true"
os.environ["LANGCHAIN_TRACING_V2"] = "true"
from dotenv import load_dotenv  # noqa: E402

load_dotenv(REPO / ".env")
os.environ.pop("AULA_VIVA_LLM", None)

from langgraph.types import Command  # noqa: E402
import aula_viva  # noqa: E402
from aula_viva.dados import redacoes, temas  # noqa: E402
from aula_viva.grafo import MemorySaver, construir_grafo, entrada  # noqa: E402
from aula_viva.llm import modo_llm  # noqa: E402

assert pathlib.Path(aula_viva.__file__).resolve().is_relative_to(raiz), aula_viva.__file__
print("código:", pathlib.Path(aula_viva.__file__).parent, "| modo LLM:", modo_llm())
assert modo_llm() == "gemini", "precisa do Gemini real"

red = next(x for x in redacoes() if x["id"] == args.redacao)
g = construir_grafo(MemorySaver())
thread = f"r23-{args.rotulo}-{time.strftime('%H%M%S')}"
ids = {"invoke": str(uuid.uuid4()), "resume": str(uuid.uuid4())}
meta = {"experimento": "R23-erro-producao", "versao": args.rotulo, "redacao": args.redacao}
cfg = {"configurable": {"thread_id": thread}, "run_name": f"R23 {args.rotulo} corrigir {args.redacao}",
       "run_id": ids["invoke"], "metadata": meta, "tags": ["R23", args.rotulo]}
t0 = time.time()
r = g.invoke(entrada("Corrija esta redação", red["texto"], temas()[red["tema"]]), cfg)
if "__interrupt__" in r:
    print("HITL (interrupt) → aprovar")
    cfg2 = {**cfg, "run_id": ids["resume"], "run_name": f"R23 {args.rotulo} resume {args.redacao}"}
    r = g.invoke(Command(resume={"acao": "aprovar"}), cfg2)
else:
    ids.pop("resume")
print("notas:", r.get("correcao", {}).get("notas"), "tempo:", round(time.time() - t0, 1), "s")

from langsmith import Client  # noqa: E402
from langchain_core.tracers.langchain import wait_for_all_tracers  # noqa: E402

wait_for_all_tracers()
saida = {"rotulo": args.rotulo, "raiz_codigo": str(raiz.name), "redacao": args.redacao, "thread": thread,
         "inicio_epoch": t0, "fim_epoch": time.time(), "run_ids": ids, "projeto": os.environ["LANGSMITH_PROJECT"],
         "notas": r.get("correcao", {}).get("notas")}
dest = REPO / "docs/evidencias/erro_producao" / f"langsmith_{args.rotulo}.json"
dest.write_text(json.dumps(saida, indent=2, ensure_ascii=False), encoding="utf-8")
print("gravado:", dest)
