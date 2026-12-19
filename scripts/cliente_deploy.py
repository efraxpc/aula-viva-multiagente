"""Cliente do deploy (R18): usa a API do LangGraph Platform servida por `uv run langgraph dev`.
Mostra ASSISTANTS, THREADS e RUNS + Agent Card A2A no caminho de descoberta, e o HITL via API (resume).

    terminal 1:  uv run langgraph dev --no-browser --port 2024
    terminal 2:  uv run python scripts/cliente_deploy.py
"""
import json
import sys
import pathlib

import httpx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from aula_viva.dados import redacoes, temas  # noqa: E402

URL = "http://127.0.0.1:2024"
c = httpx.Client(base_url=URL, timeout=300)
saida = {}

card = c.get("/.well-known/agent.json").json()
print("A2A Agent Card:", card["name"], "| skills:", [s["id"] for s in card["skills"]])
saida["agent_card"] = card["name"]

assistants = c.post("/assistants/search", json={"graph_id": "aula_viva"}).json()
aid = assistants[0]["assistant_id"]
print("assistant:", aid, assistants[0]["graph_id"])
saida["assistant"] = aid

th = c.post("/threads", json={"metadata": {"professor": "prof-demo"}}).json()
print("thread:", th["thread_id"])
saida["thread"] = th["thread_id"]

pedido = "Quais habilidades da BNCC trabalham frações equivalentes no 6º ano de matemática?"
run = c.post(f"/threads/{th['thread_id']}/runs/wait", json={
    "assistant_id": aid, "input": {"messages": [{"role": "user", "content": pedido}], "pedido": pedido,
                                   "perfil": "professor", "redacao": "", "tema": ""}}).json()
print("run 1 (copiloto):", run.get("resposta", "")[:300].replace("\n", " "))
saida["run1_trajetoria"] = run.get("trajetoria")

# correção com HITL forçado pela regra de discrepância/auditor: usa a R05 (sem proposta de intervenção)
red = next(r for r in redacoes() if r["id"] == "R05")
th2 = c.post("/threads", json={}).json()
r2 = c.post(f"/threads/{th2['thread_id']}/runs/wait", json={
    "assistant_id": aid, "input": {"messages": [{"role": "user", "content": "Corrija esta redação"}],
                                   "pedido": "Corrija esta redação", "perfil": "professor",
                                   "redacao": red["texto"], "tema": temas()[red["tema"]],
                                   "exigir_revisao": True}}).json()
estado = c.get(f"/threads/{th2['thread_id']}/state").json()
interrupts = [i for t in estado.get("tasks", []) for i in t.get("interrupts", [])]
if interrupts:
    print("run 2 PAUSADO (interrupt) →", json.dumps(interrupts[0]["value"].get("notas_propostas")), "next:", estado.get("next"))
    r3 = c.post(f"/threads/{th2['thread_id']}/runs/wait", json={
        "assistant_id": aid, "command": {"resume": {"acao": "editar", "notas": {"C1": 160}, "professor": "prof-demo"}}}).json()
    print("run 3 (resume/editar C1=160):", r3["correcao"]["notas"], r3["correcao"]["total"])
    saida["hitl_api"] = {"interrupt": interrupts[0]["value"].get("notas_propostas"), "apos_resume": r3["correcao"]["notas"]}
else:
    print("run 2 concluído sem HITL:", r2.get("correcao", {}).get("notas"))
    saida["hitl_api"] = None
runs = c.get(f"/threads/{th2['thread_id']}/runs").json()
print("runs na thread 2:", [(r["run_id"][:8], r["status"]) for r in runs])
saida["runs_thread2"] = [r["status"] for r in runs]
pathlib.Path("docs/evidencias").mkdir(parents=True, exist_ok=True)
pathlib.Path("docs/evidencias/deploy_langgraph_dev.json").write_text(json.dumps(saida, indent=2, ensure_ascii=False), encoding="utf-8")
