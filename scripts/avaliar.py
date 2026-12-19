"""Avaliação do sistema multiagente em 3 granularidades (R21/R22) + comparação ReAct × Plan-and-Execute (R6)
+ Agent Router v1 × v2 (R25) + calibração dos pesos do consenso (R26).

    uv run python scripts/avaliar.py                 # modo real (Gemini) se houver chave
    AULA_VIVA_LLM=dummy uv run python scripts/avaliar.py
    uv run python scripts/avaliar.py --so corretor   # subconjunto: rota | corretor | planos
    uv run python scripts/avaliar.py --langsmith     # também cria datasets/experimentos no LangSmith (requer chave)

Saída: docs/evidencias/avaliacao_<modo>.json (+ resumo no terminal).
"""
import argparse
import concurrent.futures as cf
import json
import pathlib
import statistics
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from langchain_core.messages import HumanMessage, SystemMessage  # noqa: E402
from langgraph.types import Command  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from aula_viva.copiloto import plano_react_puro  # noqa: E402
from aula_viva.corretor import COMPETENCIAS  # noqa: E402
from aula_viva.dados import DADOS  # noqa: E402
from aula_viva.grafo import MemorySaver, construir_grafo, entrada  # noqa: E402
from aula_viva.llm import estruturado, modo_llm  # noqa: E402
from aula_viva.observabilidade import TracerLocal, configurar_langsmith, resumo_trace  # noqa: E402
from aula_viva.router import extrair_intencao, rotear_v1, rotear_v2  # noqa: E402
from avaliacao import avaliadores as A  # noqa: E402
from avaliacao.datasets import dataset_corretor, dataset_planos, dataset_roteamento  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent
EVID = RAIZ / "docs/evidencias"
EVID.mkdir(parents=True, exist_ok=True)


def aplicar(avals, outputs, ref):
    res = {}
    for f in avals:
        r = f(outputs, ref)
        if r["score"] is not None:
            res[r["key"]] = r["score"]
    return res


def media(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.mean(xs), 3) if xs else None


# ------------------------------------------------------------------ roteamento (passo) v1 × v2
def avaliar_rota():
    linhas = []
    for ex in dataset_roteamento():
        p, esperado = ex["inputs"]["pedido"], ex["reference_outputs"]["destino"]
        t0 = time.time()
        it = extrair_intencao(p)
        v2 = rotear_v2(it)
        linhas.append({"id": ex["id"], "pedido": p, "esperado": esperado, "v1": rotear_v1(p), "v2": v2,
                       "intencao": it.model_dump(), "lat_s": round(time.time() - t0, 2)})
    acc1 = media([l["v1"] == l["esperado"] for l in linhas])
    acc2 = media([l["v2"] == l["esperado"] for l in linhas])
    print(f"[rota] acurácia v1(if/else)={acc1}  v2(Agent Router)={acc2}")
    return {"linhas": linhas, "acc_v1": acc1, "acc_v2": acc2}


# ------------------------------------------------------------------ corretor (resposta, passo, trajetória)
def rodar_corretor(ex):
    g = construir_grafo(MemorySaver())
    tr = TracerLocal(f"aval_{ex['id']}")
    cfg = {"configurable": {"thread_id": ex["id"]}, "callbacks": [tr], "run_name": f"aval:{ex['id']}"}
    t0 = time.time()
    out = g.invoke(entrada(**ex["inputs"]), cfg)
    hitl = False
    if "__interrupt__" in out:
        hitl = True
        out = g.invoke(Command(resume={"acao": "aprovar", "professor": "avaliacao-automatica"}), cfg)
    lat = time.time() - t0
    outputs = {"correcao": out["correcao"], "trajetoria": out["trajetoria"], "destino": out["destino"],
               "redacao_enviada_llm": out["redacao"], "hitl": hitl}
    return ex, outputs, lat, resumo_trace(tr.arquivo)


def avaliar_corretor():
    linhas = []
    with cf.ThreadPoolExecutor(3) as pool:
        for ex, outputs, lat, tr in pool.map(rodar_corretor, dataset_corretor()):
            sc = aplicar(A.AVALIADORES_CORRETOR, outputs, ex["reference_outputs"])
            linhas.append({"id": ex["id"], "perfil": ex["reference_outputs"]["perfil"], "ref": ex["reference_outputs"]["notas"],
                           "ref_total": ex["reference_outputs"]["total"], "notas": outputs["correcao"]["notas"],
                           "total": outputs["correcao"]["total"], "hitl": outputs["hitl"],
                           "auditoria": outputs["correcao"]["auditoria"],
                           "auditoria_antes": outputs["correcao"].get("auditoria_antes"),
                           "rodadas": outputs["correcao"].get("consenso_rodadas"),
                           "lat_s": round(lat, 1), "trace": tr, "scores": sc})
            print(f"[corretor] {ex['id']} total={outputs['correcao']['total']} ref={ex['reference_outputs']['total']} "
                  f"hitl={outputs['hitl']} scores={sc}")
    linhas.sort(key=lambda l: l["id"])
    chaves = sorted({k for l in linhas for k in l["scores"]})
    agg = {k: media([l["scores"].get(k) for l in linhas]) for k in chaves}
    # erro por passada (antes do consenso) → pesos de confiabilidade (R26)
    erros = {"analitica": [], "holistica": []}
    for l in linhas:
        for r in l["rodadas"] or []:
            for p, n in r["inicial"].items():
                erros[p].append(abs(n - l["ref"][r["competencia"]]))
    mae_passada = {p: media(v) for p, v in erros.items()}
    mae_consenso = media([abs(l["notas"][c] - l["ref"][c]) for l in linhas for c in COMPETENCIAS])
    print(f"[corretor] agregados={agg}\n[corretor] MAE por passada={mae_passada} MAE consenso={mae_consenso}")
    return {"linhas": linhas, "agregado": agg, "mae_por_passada": mae_passada, "mae_consenso_por_comp": mae_consenso}


# ------------------------------------------------------------------ planos: P&E (sistema) × ReAct puro
class Juiz(BaseModel):
    nota: int = Field(description="1 a 5: alinhamento à BNCC, adequação ao ano, qualidade dos exercícios e DUA quando pedido.")
    justificativa: str


def juiz_plano(pedido, plano):
    """LLM-as-judge (modelo forte); no dummy devolve None (não avalia)."""
    if modo_llm() == "dummy":
        return None
    j = estruturado(Juiz, [SystemMessage(content="Você é coordenador(a) pedagógico(a). Avalie o plano de 1 a 5 com rigor."),
                           HumanMessage(content=f"Pedido: {pedido}\nPlano: {json.dumps(plano, ensure_ascii=False)[:4000]}")],
                    lambda: None)
    return j.nota


def rodar_plano(ex):
    g = construir_grafo(MemorySaver())
    tr = TracerLocal(f"aval_{ex['id']}_pe")
    t0 = time.time()
    out = g.invoke(entrada(ex["inputs"]["pedido"]), {"configurable": {"thread_id": ex["id"]}, "callbacks": [tr]})
    lat_pe = time.time() - t0
    o_pe = {"plano": out["plano"], "trajetoria": out["trajetoria"], "destino": out["destino"]}
    tr2 = TracerLocal(f"aval_{ex['id']}_react")
    t0 = time.time()
    try:
        from langchain_core.runnables import RunnableLambda
        # RunnableLambda propaga os callbacks (tracer) para o grafo ReAct interno
        r = RunnableLambda(lambda x: plano_react_puro(x, out.get("intencao") or None)).invoke(
            ex["inputs"]["pedido"], {"callbacks": [tr2]})
        o_re = {"plano": r["plano"], "erro": None}
    except Exception as e:  # noqa: BLE001
        o_re = {"plano": {}, "erro": f"{type(e).__name__}: {e}"[:200]}
    lat_re = time.time() - t0
    return ex, o_pe, lat_pe, resumo_trace(tr.arquivo), o_re, lat_re, resumo_trace(tr2.arquivo)


def avaliar_planos():
    linhas = []
    with cf.ThreadPoolExecutor(3) as pool:
        for ex, o_pe, lat_pe, tr_pe, o_re, lat_re, tr_re in pool.map(rodar_plano, dataset_planos()):
            ref = ex["reference_outputs"]
            s_pe = aplicar(A.AVALIADORES_PLANO, o_pe, ref)
            s_re = aplicar([A.plano_completo, A.codigos_bncc_validos], o_re, ref)
            s_pe["resposta.juiz_llm"] = juiz_plano(ex["inputs"]["pedido"], o_pe["plano"])
            s_re["resposta.juiz_llm"] = juiz_plano(ex["inputs"]["pedido"], o_re["plano"] or {"vazio": o_re["erro"]})
            linhas.append({"id": ex["id"], "pedido": ex["inputs"]["pedido"],
                           "pe": {"scores": s_pe, "lat_s": round(lat_pe, 1), "trace": tr_pe, "habilidades": o_pe["plano"].get("habilidades")},
                           "react": {"scores": s_re, "lat_s": round(lat_re, 1), "trace": tr_re, "habilidades": o_re["plano"].get("habilidades"),
                                     "erro": o_re["erro"]}})
            print(f"[planos] {ex['id']} P&E={s_pe} {lat_pe:.0f}s | ReAct={s_re} {lat_re:.0f}s")
    linhas.sort(key=lambda l: l["id"])
    resumo = {}
    for arq in ("pe", "react"):
        ks = sorted({k for l in linhas for k in l[arq]["scores"]})
        resumo[arq] = {k: media([l[arq]["scores"].get(k) for l in linhas]) for k in ks}
        resumo[arq] |= {"lat_media_s": media([l[arq]["lat_s"] for l in linhas]),
                        "chamadas_llm_media": media([l[arq]["trace"]["chamadas_llm"] for l in linhas]),
                        "tokens_medios": media([l[arq]["trace"]["tokens"] for l in linhas])}
    print(f"[planos] resumo={json.dumps(resumo, ensure_ascii=False)}")
    return {"linhas": linhas, "resumo": resumo}


def enviar_langsmith(res):
    """Cria datasets e experimentos no LangSmith com os MESMOS avaliadores (requer LANGSMITH_API_KEY)."""
    from langsmith import Client, evaluate
    cli = Client()
    nome = "aula-viva-corretor"
    if not cli.has_dataset(dataset_name=nome):
        ds = cli.create_dataset(nome, description="Redações sintéticas com notas de referência (Aula Viva)")
        cli.create_examples(dataset_id=ds.id, examples=[{"inputs": e["inputs"], "outputs": e["reference_outputs"]}
                                                        for e in dataset_corretor()])

    def alvo(inputs):
        _, outputs, _, _ = rodar_corretor({"id": str(time.time()), "inputs": inputs})
        return outputs

    evaluate(alvo, data=nome, evaluators=A.AVALIADORES_CORRETOR, experiment_prefix="aula-viva-corretor")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--so", choices=["rota", "corretor", "planos"])
    ap.add_argument("--langsmith", action="store_true")
    a = ap.parse_args()
    ls = configurar_langsmith()
    modo = modo_llm()
    arq = EVID / f"avaliacao_{modo}.json"
    res = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {}
    res["modo"] = modo
    res["langsmith"] = ls
    if a.so in (None, "rota"):
        res["rota"] = avaliar_rota()
    if a.so in (None, "corretor"):
        res["corretor"] = avaliar_corretor()
        if modo != "dummy":
            m = res["corretor"]["mae_por_passada"]
            inv = {p: 1 / (v + 10) for p, v in m.items()}
            tot = sum(inv.values())
            pesos = {p: round(v / tot, 3) for p, v in inv.items()}
            (DADOS / "pesos_consenso.json").write_text(json.dumps(
                {"pesos": pesos, "origem": f"1/(MAE+10) por passada na avaliação {modo} de {time.strftime('%d/%m/%Y')}",
                 "mae": m}, indent=2, ensure_ascii=False), encoding="utf-8")
            print("[consenso] pesos calibrados:", pesos)
    if a.so in (None, "planos"):
        res["planos"] = avaliar_planos()
    arq.write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print("salvo em", arq)
    if a.langsmith:
        if ls:
            enviar_langsmith(res)
        else:
            print("LANGSMITH_API_KEY ausente: experimentos não enviados (resultados locais salvos).")
