"""R29 — compara o avaliador C1 em LangGraph (aula_viva.corretor.avaliador) com a versão Google ADK
(frameworks/adk_avaliador_c1.py, rodada antes no venv do ADK → docs/evidencias/adk_c1.json).

    uv run python scripts/comparar_frameworks.py   → docs/evidencias/frameworks_c1.json
"""
import json
import pathlib
import statistics
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from aula_viva.corretor import avaliador  # noqa: E402
from aula_viva.dados import redacoes, temas  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent
adk = json.loads((RAIZ / "docs/evidencias/adk_c1.json").read_text(encoding="utf-8"))
adk_por_id = {x["id"]: x for x in adk["c1"]}
linhas = []
for r in redacoes():
    t0 = time.time()
    out = avaliador({"competencia": "C1", "passada": "analitica", "redacao": r["texto"], "tema": temas()[r["tema"]]})
    a = out["avaliacoes"][0]
    linhas.append({"id": r["id"], "ref": r["referencia"]["C1"], "langgraph": a["nota"], "lg_lat": round(time.time() - t0, 2),
                   "adk": adk_por_id[r["id"]]["adk_nota"], "adk_lat": adk_por_id[r["id"]]["latencia_s"]})
    print(linhas[-1])


def mae(k):
    return round(statistics.mean(abs(l[k] - l["ref"]) for l in linhas if l[k] is not None), 1)


resumo = {"mae_langgraph": mae("langgraph"), "mae_adk": mae("adk"),
          "lat_langgraph": round(statistics.mean(l["lg_lat"] for l in linhas), 2),
          "lat_adk": round(statistics.mean(l["adk_lat"] for l in linhas), 2),
          "concordancia_exata": sum(l["langgraph"] == l["adk"] for l in linhas) / len(linhas),
          "linhas_de_codigo": {"langgraph_avaliador": "≈35 (avaliador + prompt) dentro do subgrafo",
                               "adk_avaliador": "≈12 (LlmAgent + output_schema) + runner/sessão"}}
print(resumo)
(RAIZ / "docs/evidencias/frameworks_c1.json").write_text(json.dumps({"resumo": resumo, "linhas": linhas}, indent=2, ensure_ascii=False),
                                                         encoding="utf-8")
