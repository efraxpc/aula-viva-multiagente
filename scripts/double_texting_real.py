"""R16 — double-texting no GRAFO REAL implantado (LangGraph Platform local, `langgraph dev`).

Diferente de `benchmark_double_texting.py` (executor simulado com sleep), aqui os dois pedidos vão para a API do
servidor que roda `aula_viva/servidor.py:grafo` (o mesmo grafo da demo e da UI), na MESMA thread, com 1 s de
intervalo, usando o `multitask_strategy` nativo da plataforma:

  reject    → o 2º pedido recebe HTTP 409 enquanto o 1º roda
  enqueue   → o 2º espera o 1º terminar e roda depois (dois runs `success`)
  interrupt → o 1º é interrompido (status `interrupted`) e o 2º roda
  rollback  → o 1º é cancelado e apagado da thread; só o 2º fica

Depois aplica a POLÍTICA DO AULA VIVA (`aula_viva/double_texting.py::ControladorMultitarefa`, estratégia
`aula_viva`) na frente da mesma API: a mesma redação reenviada na mesma thread NÃO cria um segundo run
(idempotência por hash), e um pedido diferente vai para a fila do servidor com `multitask_strategy=enqueue`.
A prova é a lista de runs da thread lida do próprio servidor.

    terminal 1:  ./project.sh start          (ou: uv run langgraph dev --no-browser --no-reload)
    terminal 2:  uv run python scripts/double_texting_real.py
Saída: docs/evidencias/double_texting_real.json

Versão do vídeo, SEM Gemini (~25 s): `./project.sh start-demo` + `uv run python scripts/double_texting_real.py --video`
→ via langgraph_sdk, uma thread por caso de uso de `POLITICA_DOUBLE_TEXTING`: reject → HTTP 409 · enqueue → 2 runs
success · interrupt → run1 interrupted · rollback → run1 apagado; depois a política do app (mesma redação = 0 run
novo). Grava docs/evidencias/double_texting_dummy.json.
"""
import asyncio
import json
import pathlib
import sys
import time

import httpx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from aula_viva.dados import redacoes, temas  # noqa: E402
from aula_viva.double_texting import ControladorMultitarefa, hash_redacao  # noqa: E402

URL = "http://127.0.0.1:2024"
PEDIDO_1 = "Crie um plano de aula de matemática para o 6º ano sobre frações equivalentes"
PEDIDO_2 = "Agora gere mais 3 exercícios de frações equivalentes para a mesma turma do 6º ano"
T0 = time.time()


def ts() -> str:
    return f"{time.time() - T0:6.1f}s"


def inp(pedido: str, redacao: str = "", tema: str = "") -> dict:
    return {"messages": [{"role": "user", "content": pedido}], "pedido": pedido, "perfil": "professor",
            "redacao": redacao, "tema": tema}


async def estrategia_nativa(c: httpx.AsyncClient, aid: str, estrategia: str) -> dict:
    th = (await c.post("/threads", json={"metadata": {"r16": estrategia}})).json()["thread_id"]
    log = []
    r1 = (await c.post(f"/threads/{th}/runs", json={"assistant_id": aid, "input": inp(PEDIDO_1)})).json()
    log.append(f"{ts()} pedido 1 criado run={r1['run_id'][-12:]} status={r1['status']}")
    await asyncio.sleep(1.0)
    resp2 = await c.post(f"/threads/{th}/runs", json={"assistant_id": aid, "input": inp(PEDIDO_2),
                                                      "multitask_strategy": estrategia})
    r2 = resp2.json() if resp2.status_code < 300 else None
    log.append(f"{ts()} pedido 2 (multitask_strategy={estrategia}) → HTTP {resp2.status_code}"
               + (f" run={r2['run_id'][-12:]} status={r2['status']}" if r2 else f" {resp2.text[:120]}"))
    for r in (r1, r2):
        if r:
            try:
                await c.get(f"/threads/{th}/runs/{r['run_id']}/join")
            except httpx.HTTPError:
                pass
    runs = (await c.get(f"/threads/{th}/runs")).json()
    estado = (await c.get(f"/threads/{th}/state")).json()
    humanas = [m["content"] for m in estado["values"].get("messages", []) if m.get("type") == "human"]
    finais = {r["run_id"]: r["status"] for r in runs}
    res = {"estrategia": estrategia, "thread": th,
           "http_pedido2": resp2.status_code,
           "run1": {"id": r1["run_id"], "status_final": finais.get(r1["run_id"], "apagado (rollback)")},
           "run2": {"id": r2["run_id"], "status_final": finais.get(r2["run_id"])} if r2 else None,
           "runs_na_thread": [{"id": r["run_id"][-12:], "status": r["status"]} for r in runs],
           "pedidos_no_historico_da_thread": humanas,
           "trajetoria_final": estado["values"].get("trajetoria"), "log": log}
    log.append(f"{ts()} fim: runs={res['runs_na_thread']} pedidos no histórico={len(humanas)}")
    print(f"\n[{estrategia}]\n  " + "\n  ".join(log))
    return res


async def politica_aula_viva(c: httpx.AsyncClient, aid: str) -> dict:
    """ControladorMultitarefa (política do Aula Viva) na frente da API real."""
    th = (await c.post("/threads", json={"metadata": {"r16": "aula_viva"}})).json()["thread_id"]
    criados = []

    async def executar(thread_id: str, pedido: dict) -> dict:
        r = (await c.post(f"/threads/{thread_id}/runs", json={"assistant_id": aid, "input": pedido,
                                                              "multitask_strategy": "enqueue"})).json()
        criados.append(r["run_id"])
        await c.get(f"/threads/{thread_id}/runs/{r['run_id']}/join")
        st = (await c.get(f"/threads/{thread_id}/state")).json()["values"]
        return {"run_id": r["run_id"], "total": (st.get("correcao") or {}).get("total"),
                "destino": st.get("destino")}

    ctl = ControladorMultitarefa(executar)
    red = next(r for r in redacoes() if r["id"] == "R01")
    corr = inp("Corrija esta redação", red["texto"], temas()[red["tema"]])
    reenvio = inp("Corrija esta redação", red["texto"] + "  ", temas()[red["tema"]])   # mesmo texto + espaços
    t1 = asyncio.create_task(ctl.enviar(th, corr, "aula_viva", "correção R01"))
    await asyncio.sleep(1.0)
    t2 = asyncio.create_task(ctl.enviar(th, reenvio, "aula_viva", "reenvio da mesma redação"))
    await asyncio.sleep(0.5)
    t3 = asyncio.create_task(ctl.enviar(th, inp(PEDIDO_1), "aula_viva", "pedido diferente (plano)"))
    res = await asyncio.gather(t1, t2, t3)
    runs = (await c.get(f"/threads/{th}/runs")).json()
    out = {"estrategia": "aula_viva (ControladorMultitarefa + multitask_strategy=enqueue no servidor)", "thread": th,
           "hash_redacao": hash_redacao(red["texto"]), "hash_reenvio": hash_redacao(reenvio["redacao"]),
           "resultados": [{"rotulo": r["rotulo"], "status": r["status"],
                           "run_id": (r["resultado"] or {}).get("run_id", "")[-12:],
                           "total": (r["resultado"] or {}).get("total"),
                           "destino": (r["resultado"] or {}).get("destino")} for r in res],
           "runs_criados_no_servidor": len(criados),
           "runs_na_thread": [{"id": r["run_id"][-12:], "status": r["status"]} for r in runs],
           "log": ctl.log}
    if "--video" not in sys.argv:
        print("\n[aula_viva]\n  " + "\n  ".join(ctl.log) + f"\n  runs no servidor: {out['runs_na_thread']}")
    return out


CASOS_VIDEO = [   # (estratégia da plataforma, caso de uso declarado em POLITICA_DOUBLE_TEXTING)
    ("reject", "corretor_hitl"), ("enqueue", "assistente"),
    ("interrupt", "copiloto_correcao_rapida"), ("rollback", "pedro_cotacao")]


async def video():
    """Demo ao vivo do R16 via langgraph_sdk (threads/runs), funciona SEM Gemini.

    Servidor: `./project.sh start-demo` (= AULA_VIVA_LLM=dummy + AULA_VIVA_ATRASO_S=2.5 → o 1º run fica ~2,5 s
    rodando, então o 2º pedido chega com a thread ocupada). Cada estratégia vem da política declarada.
    Grava docs/evidencias/double_texting_dummy.json.
    """
    from langgraph_sdk import get_client
    from aula_viva.double_texting import POLITICA_DOUBLE_TEXTING, kwargs_run

    client = get_client(url=URL)
    aid = (await client.assistants.search(graph_id="aula_viva"))[0]["assistant_id"]
    print(f"langgraph_sdk → {URL} · assistant aula_viva {aid[-12:]}")
    saida = {"descricao": "R16 ao vivo em modo dummy (AULA_VIVA_ATRASO_S) via langgraph_sdk", "servidor": URL,
             "casos": []}
    for esperado, caso in CASOS_VIDEO:
        kw = kwargs_run(caso)
        assert kw["multitask_strategy"] == esperado
        th = (await client.threads.create(metadata={"r16": caso}))["thread_id"]
        r1 = await client.runs.create(th, aid, input=inp(PEDIDO_1), **kw)
        await asyncio.sleep(0.7)
        try:
            r2 = await client.runs.create(th, aid, input=inp(PEDIDO_2), **kw)
            http2 = 200
        except Exception as e:   # reject → httpx.HTTPStatusError 409
            r2, http2 = None, getattr(getattr(e, "response", None), "status_code", str(e))
        for r in (r2, r1):
            if r:
                try:
                    await client.runs.join(th, r["run_id"])
                except Exception:
                    pass
        runs = await client.runs.list(th)
        st = {r["run_id"]: r["status"] for r in runs}
        s1 = st.get(r1["run_id"], "apagado")
        s2 = st.get(r2["run_id"]) if r2 else f"HTTP {http2}"
        print(f"{ts()} [{caso:<24}] multitask_strategy={esperado:<9} → 2º pedido: "
              f"{'HTTP ' + str(http2) if not r2 else 'aceito'} · run1={s1} · run2={s2} · runs na thread={len(runs)}")
        saida["casos"].append({"caso": caso, "multitask_strategy": esperado,
                               "justificativa": POLITICA_DOUBLE_TEXTING[caso].justificativa, "thread": th,
                               "http_pedido2": http2, "run1": s1, "run2": s2, "runs_na_thread": len(runs)})
    # política da aplicação: mesma redação na mesma thread → não cria 2º run
    async with httpx.AsyncClient(base_url=URL, timeout=600) as c:
        pol = await politica_aula_viva(c, aid)
    saida["politica_aula_viva"] = {"runs_criados_no_servidor": pol["runs_criados_no_servidor"],
                                   "resultados": pol["resultados"]}
    print(f"{ts()} política do app: 3 envios (2× mesma redação + 1 plano) → {pol['runs_criados_no_servidor']} runs criados")
    saida["duracao_total_s"] = round(time.time() - T0, 1)
    dest = pathlib.Path(__file__).resolve().parent.parent / "docs/evidencias/double_texting_dummy.json"
    dest.write_text(json.dumps(saida, indent=2, ensure_ascii=False), encoding="utf-8")
    print("gravado:", dest.name)


async def main():
    async with httpx.AsyncClient(base_url=URL, timeout=600) as c:
        aid = (await c.post("/assistants/search", json={"graph_id": "aula_viva"})).json()[0]["assistant_id"]
        info = (await c.get("/info")).json() if (await c.get("/info")).status_code == 200 else {}
        saida = {"descricao": "R16: double-texting no grafo real servido por `langgraph dev` (mesma thread, 2º pedido "
                              "1 s depois)", "servidor": URL, "assistant": aid,
                 "versao_api": info.get("version"), "pedido_1": PEDIDO_1, "pedido_2": PEDIDO_2, "nativas": []}
        for e in ("reject", "enqueue", "interrupt", "rollback"):
            saida["nativas"].append(await estrategia_nativa(c, aid, e))
        saida["politica_aula_viva"] = await politica_aula_viva(c, aid)
    saida["duracao_total_s"] = round(time.time() - T0, 1)
    dest = pathlib.Path(__file__).resolve().parent.parent / "docs/evidencias/double_texting_real.json"
    dest.write_text(json.dumps(saida, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\ngravado:", dest)


asyncio.run(video() if "--video" in sys.argv else main())
