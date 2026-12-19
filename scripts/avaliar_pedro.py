"""Avaliação do Pedro Escolar (5 pedidos com recomendação de referência congelada) + evidência de execução real.

    uv run python scripts/avaliar_pedro.py                 # roda os 5 casos (Gemini se houver chave; senão dummy)
    uv run python scripts/avaliar_pedro.py --langsmith     # + dataset 'aula-viva-pedro-escolar' e experimento no LangSmith
    uv run python scripts/avaliar_pedro.py --evidencia     # + 1 execução completa (stream, interrupt, resume) salva em JSON

Saídas: docs/evidencias/pedro_escolar_avaliacao_<modo>.json e docs/evidencias/pedro_escolar_<modo>_execucao.json
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time
import uuid

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from langgraph.types import Command  # noqa: E402

from aula_viva.grafo import MemorySaver, construir_grafo, entrada  # noqa: E402
from aula_viva.llm import modo_llm  # noqa: E402
from aula_viva.observabilidade import TracerLocal, configurar_langsmith, resumo_trace  # noqa: E402
from avaliacao import avaliadores as A  # noqa: E402
from avaliacao.datasets import dataset_pedro  # noqa: E402

EVID = pathlib.Path(__file__).resolve().parent.parent / "docs" / "evidencias"


def rodar(pedido: str, thread: str, callbacks=None, aprovar: bool = True) -> dict:
    g = construir_grafo(MemorySaver())
    cfg = {"configurable": {"thread_id": thread}, "callbacks": callbacks or [],
           "metadata": {"agente": "pedro_escolar"}, "run_name": "aula-viva/pedro-escolar"}
    t0 = time.time()
    out = g.invoke(entrada(pedido), cfg)
    interrupcoes = []
    st = g.get_state(cfg)
    while st.next:
        intr = [i.value for t in st.tasks for i in t.interrupts]
        if not intr:
            break
        interrupcoes.append(intr[0])
        out = g.invoke(Command(resume={"acao": "aprovar" if aprovar else "rejeitar", "coordenador": "coord-avaliacao"}), cfg)
        st = g.get_state(cfg)
    return {"compra": out.get("compra", {}), "destino": out.get("destino"), "trajetoria": out.get("trajetoria", []),
            "resposta": out.get("resposta", ""), "interrupcoes": interrupcoes, "lat_s": round(time.time() - t0, 2)}


def avaliar() -> dict:
    linhas = []
    for ex in dataset_pedro():
        tr = TracerLocal(f"pedro_{ex['id']}_{modo_llm()}")
        o = rodar(ex["inputs"]["pedido"], f"aval-{ex['id']}-{uuid.uuid4().hex[:6]}", [tr])
        scores = {r["key"]: r["score"] for r in (f(o, ex["reference_outputs"]) for f in A.AVALIADORES_PEDRO)}
        scores["roteamento"] = float(o["destino"] == "pedro_escolar")
        linhas.append({"id": ex["id"], "pedido": ex["inputs"]["pedido"], "scores": scores,
                       "vencedoras": [(i.get("vencedora") or {}).get("oferta_id") for i in o["compra"].get("itens", [])],
                       "total_centavos": o["compra"].get("total_centavos"), "status": o["compra"].get("status"),
                       "fonte_explicacao": o["compra"].get("fonte_explicacao"), "lat_s": o["lat_s"],
                       "trace": resumo_trace(tr.arquivo)})
        print(f"[{ex['id']}] {scores} {linhas[-1]['vencedoras']} {o['lat_s']}s")
    ks = linhas[0]["scores"].keys()
    resumo = {k: round(sum(l["scores"][k] for l in linhas) / len(linhas), 3) for k in ks}
    return {"modo": modo_llm(), "data": time.strftime("%Y-%m-%d %H:%M"), "resumo": resumo, "linhas": linhas}


def enviar_langsmith():
    from langsmith import Client, evaluate
    cli = Client()
    nome = "aula-viva-pedro-escolar"
    if not cli.has_dataset(dataset_name=nome):
        ds = cli.create_dataset(nome, description="Pedro Escolar: 5 pedidos de compra escolar (catálogo FICTÍCIO) "
                                                  "com a oferta vencedora e o total de referência")
        cli.create_examples(dataset_id=ds.id, examples=[{"inputs": e["inputs"], "outputs": e["reference_outputs"]}
                                                        for e in dataset_pedro()])

    def alvo(inputs):
        return rodar(inputs["pedido"], f"ls-{uuid.uuid4().hex[:8]}")

    r = evaluate(alvo, data=nome, evaluators=A.AVALIADORES_PEDRO, experiment_prefix=nome)
    return getattr(r, "experiment_name", None)


def evidencia() -> dict:
    """Uma execução completa com stream (subgrafos) para registrar a trajetória, o interrupt e o resume."""
    g = construir_grafo(MemorySaver())
    run_id = uuid.uuid4()
    tr = TracerLocal(f"pedro_escolar_{modo_llm()}_execucao")
    pedido = ("Preciso comprar 8 kits de robótica para o 8º ano, orçamento de R$ 3.000, prazo máximo de 15 dias, "
              "entrega no CEP 01310-100")
    cfg = {"configurable": {"thread_id": f"evid-{run_id.hex[:6]}"}, "callbacks": [tr], "run_id": run_id,
           "run_name": "aula-viva/pedro-escolar", "metadata": {"agente": "pedro_escolar", "evidencia": True}}
    eventos = []
    t0 = time.time()
    for ns, modo, dado in g.stream(entrada(pedido), cfg, stream_mode=["updates"], subgraphs=True):
        eventos += [("/".join(ns) + " › " if ns else "") + k for k in (dado or {})]
    st = g.get_state(cfg)
    intr = [i.value for t in st.tasks for i in t.interrupts]
    cfg2 = {k: v for k, v in cfg.items() if k != "run_id"} | {"run_name": "aula-viva/pedro-escolar (resume)"}
    for ns, modo, dado in g.stream(Command(resume={"acao": "aprovar", "coordenador": "coord-demo"}), cfg2,
                                   stream_mode=["updates"], subgraphs=True):
        eventos += [("/".join(ns) + " › " if ns else "") + k for k in (dado or {})]
    v = g.get_state(cfg2).values
    return {"modo": modo_llm(), "data": time.strftime("%Y-%m-%d %H:%M"), "pedido": pedido,
            "langsmith_run_id": str(run_id), "eventos_stream": eventos, "interrupt": intr,
            "compra": v.get("compra"), "trajetoria": v.get("trajetoria"), "resposta": v.get("resposta"),
            "lat_s": round(time.time() - t0, 2), "trace_local": resumo_trace(tr.arquivo)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--langsmith", action="store_true")
    ap.add_argument("--evidencia", action="store_true")
    a = ap.parse_args()
    ls = configurar_langsmith()
    res = avaliar()
    res["langsmith"] = ls
    if a.langsmith and ls:
        res["experimento_langsmith"] = enviar_langsmith()
    (EVID / f"pedro_escolar_avaliacao_{modo_llm()}.json").write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print("resumo:", res["resumo"])
    if a.evidencia:
        ev = evidencia()
        (EVID / f"pedro_escolar_{modo_llm()}_execucao.json").write_text(json.dumps(ev, indent=2, ensure_ascii=False), encoding="utf-8")
        print("evidência:", ev["compra"]["status"], ev["compra"]["total_brl"], "run_id", ev["langsmith_run_id"])
