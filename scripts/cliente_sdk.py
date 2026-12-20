"""R18 — cliente oficial `langgraph_sdk` contra o servidor LangGraph Platform (`langgraph dev` / imagem Docker).

Mostra os 4 grafos de `langgraph.json` como assistants, cria uma THREAD, faz um RUN com STREAM (modo `updates`,
um evento por nó do grafo) usando a estratégia de double texting declarada para o caso de uso, e lê o estado final.
Funciona sem Gemini (servidor em modo dummy: `./project.sh start-demo`).

    terminal 1:  ./project.sh start-demo        (ou ./project.sh start)
    terminal 2:  uv run python scripts/cliente_sdk.py
Saída: docs/evidencias/deploy_sdk.json
"""
import asyncio
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from langgraph_sdk import get_client  # noqa: E402

from aula_viva.double_texting import kwargs_run  # noqa: E402

URL = "http://127.0.0.1:2024"
PEDIDO = "Quais habilidades da BNCC trabalham frações equivalentes no 6º ano de matemática?"


async def main():
    t0 = time.time()
    client = get_client(url=URL)
    assistants = await client.assistants.search()
    print("assistants (langgraph.json):", sorted({a["graph_id"] for a in assistants}))
    aid = next(a["assistant_id"] for a in assistants if a["graph_id"] == "aula_viva")
    th = await client.threads.create(metadata={"professor": "prof-demo", "origem": "cliente_sdk"})
    print("thread:", th["thread_id"])
    nos = []
    async for ev in client.runs.stream(th["thread_id"], aid, stream_mode="updates", **kwargs_run("assistente"),
                                       input={"messages": [{"role": "user", "content": PEDIDO}], "pedido": PEDIDO,
                                              "perfil": "professor", "redacao": "", "tema": ""}):
        if ev.event == "metadata":
            print("run:", ev.data.get("run_id"), "(multitask_strategy=enqueue)")
        elif ev.event == "updates" and isinstance(ev.data, dict):
            for no in ev.data:
                nos.append(no)
                print(f"  stream → nó {no}")
    estado = await client.threads.get_state(th["thread_id"])
    resp = (estado["values"].get("resposta") or "")[:160].replace("\n", " ")
    runs = await client.runs.list(th["thread_id"])
    print("resposta:", resp)
    print("runs na thread:", [(r["run_id"][-12:], r["status"]) for r in runs])
    out = {"servidor": URL, "assistants": sorted({a["graph_id"] for a in assistants}), "thread": th["thread_id"],
           "nos_stream": nos, "trajetoria": estado["values"].get("trajetoria"), "resposta": resp,
           "runs": [r["status"] for r in runs], "duracao_s": round(time.time() - t0, 1)}
    dest = pathlib.Path(__file__).resolve().parent.parent / "docs/evidencias/deploy_sdk.json"
    dest.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print("gravado:", dest.name)


asyncio.run(main())
