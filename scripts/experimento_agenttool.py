"""R28 — diagnóstico do corretor monolítico (v1) × redesenho hierárquico com AgentTool (v2).
Também mede a resiliência: falha injetada no ponto único (v1) × falha num especialista (v2).

    uv run python scripts/experimento_agenttool.py   → docs/evidencias/agenttool.json
"""
import json
import os
import pathlib
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from aula_viva.agent_tool import corretor_hierarquico, corretor_monolitico, medir  # noqa: E402
from aula_viva.corretor import COMPETENCIAS  # noqa: E402
from aula_viva.dados import redacoes, temas  # noqa: E402
from aula_viva.llm import modo_llm  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent
linhas = []
for r in redacoes():
    tema = temas()[r["tema"]]
    v1, l1, e1 = medir(corretor_monolitico, r["texto"], tema)
    v2, l2, e2 = medir(corretor_hierarquico, r["texto"], tema)
    mae = lambda n: statistics.mean(abs(n[c] - r["referencia"][c]) for c in COMPETENCIAS) if n and len(n) == 5 else None  # noqa: E731
    linhas.append({"id": r["id"], "v1": v1, "v1_lat": l1, "v1_mae": mae(v1), "v1_erro": e1,
                   "v2": v2 and v2["notas"], "v2_lat": l2, "v2_mae": mae(v2 and v2["notas"]), "v2_erro": e2,
                   "v2_chamadas_coord": v2 and v2["chamadas_coordenador"]})
    print(linhas[-1])

r0 = redacoes()[0]
_, _, erro_v1 = medir(corretor_monolitico, r0["texto"], temas()[r0["tema"]], falhar=True)
os.environ["AULA_VIVA_FALHA_AGENTTOOL"] = "C3"
v2f, _, erro_v2 = medir(corretor_hierarquico, r0["texto"], temas()[r0["tema"]])
os.environ.pop("AULA_VIVA_FALHA_AGENTTOOL")
resil = {"v1_falha_ponto_unico": {"competencias_avaliadas": 0, "erro": erro_v1},
         "v2_falha_especialista_C3": {"competencias_avaliadas": len((v2f or {}).get("notas", {})),
                                      "notas": (v2f or {}).get("notas"), "falhas": (v2f or {}).get("falhas"), "erro": erro_v2}}
print("resiliência:", resil)


def m(k):
    xs = [l[k] for l in linhas if l[k] is not None]
    return round(statistics.mean(xs), 1) if xs else None


resumo = {"modo": modo_llm(), "v1_mae": m("v1_mae"), "v2_mae": m("v2_mae"), "v1_lat": m("v1_lat"), "v2_lat": m("v2_lat")}
print("resumo:", resumo)
(RAIZ / "docs/evidencias").mkdir(parents=True, exist_ok=True)
(RAIZ / "docs/evidencias/agenttool.json").write_text(json.dumps({"resumo": resumo, "resiliencia": resil, "linhas": linhas},
                                                                indent=2, ensure_ascii=False), encoding="utf-8")
