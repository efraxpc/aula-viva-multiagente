"""Executa casos reais (Gemini) com tracing (LangSmith se houver chave + tracer local JSONL).

uv run python scripts/trace_real.py plano          # 1 plano de aula
uv run python scripts/trace_real.py redacao R07    # 1 redação (aprova HITL automaticamente se houver)
"""
import json
import sys
import pathlib
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from langgraph.types import Command  # noqa: E402

from aula_viva.dados import redacoes, temas  # noqa: E402
from aula_viva.grafo import MemorySaver, construir_grafo, entrada  # noqa: E402
from aula_viva.observabilidade import TracerLocal, configurar_langsmith, resumo_trace  # noqa: E402

configurar_langsmith()
modo = sys.argv[1] if len(sys.argv) > 1 else "plano"
nome = f"{modo}_{sys.argv[2] if len(sys.argv) > 2 else ''}_{time.strftime('%H%M%S')}".replace("__", "_")
tr = TracerLocal(nome)
g = construir_grafo(MemorySaver())
cfg = {"configurable": {"thread_id": nome}, "callbacks": [tr], "run_name": f"aula-viva:{modo}"}
t0 = time.time()
if modo == "plano":
    pedido = sys.argv[2] if len(sys.argv) > 2 else "Crie um plano de aula de matemática para o 6º ano sobre frações equivalentes, com um aluno com TEA"
    r = g.invoke(entrada(pedido), cfg)
else:
    red = next(x for x in redacoes() if x["id"] == sys.argv[2])
    r = g.invoke(entrada("Corrija esta redação", red["texto"], temas()[red["tema"]]), cfg)
    if "__interrupt__" in r:
        print("INTERRUPT:", json.dumps(r["__interrupt__"][0].value, ensure_ascii=False)[:600])
        r = g.invoke(Command(resume={"acao": "aprovar"}), cfg)
    print("referência:", red["referencia"], sum(red["referencia"].values()))
print(r["resposta"])
print("trajetória:", r["trajetoria"])
print(f"tempo: {time.time() - t0:.1f}s  trace: {tr.arquivo}")
print(resumo_trace(tr.arquivo))
