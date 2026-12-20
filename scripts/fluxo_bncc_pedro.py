"""Evidência do fluxo BNCC → compra: Copiloto (6º ano, frações) → materiais_do_plano → Pedro Escolar.

    uv run python scripts/fluxo_bncc_pedro.py            # usa o modo do .env (gemini se houver chave)
    AULA_VIVA_LLM=dummy uv run python scripts/fluxo_bncc_pedro.py

Grava docs/evidencias/fluxo_bncc_pedro_<modo>.json com: habilidades do plano, pedido de compra (itens com os
códigos BNCC que os justificam), trajetória, interrupt da coordenação (se houver), itens cotados com vínculo
BNCC, alertas ESC-BNCC-01 e políticas consultadas. Se o LLM falhar (cota, rede), grava o erro real e sai com 1.
"""
import json
import pathlib
import sys
import time
import uuid

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from langgraph.types import Command  # noqa: E402

from aula_viva import llm  # noqa: E402
from aula_viva.grafo import MemorySaver, construir_grafo, entrada  # noqa: E402

PEDIDO = ("Crie um plano de aula de matemática para o 6º ano sobre frações equivalentes, 50 minutos, e cote os "
          "materiais necessários para 30 alunos, CEP 01310-100")
modo = llm.modo_llm()
destino = pathlib.Path("docs/evidencias") / f"fluxo_bncc_pedro_{modo}.json"
g = construir_grafo(MemorySaver())
cfg = {"configurable": {"thread_id": f"bncc-pedro-{uuid.uuid4().hex[:6]}"}}
reg: dict = {"modo_llm": modo, "pedido": PEDIDO, "quando": time.strftime("%Y-%m-%d %H:%M:%S")}
t0 = time.perf_counter()
try:
    out = g.invoke(entrada(PEDIDO), cfg)
    intr = [i.value for t in g.get_state(cfg).tasks for i in t.interrupts]
    if intr:
        reg["interrupt_coordenacao"] = intr[0]
        out = g.invoke(Command(resume={"acao": "aprovar", "coordenador": "coordenação (script)"}), cfg)
except Exception as e:  # erro real (ex.: 402 RESOURCE_EXHAUSTED) — registrado, nunca mascarado
    reg["erro"] = f"{type(e).__name__}: {str(e)[:400]}"
    destino.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"ERRO ({reg['erro'][:160]}) → {destino}")
    sys.exit(1)
reg["segundos"] = round(time.perf_counter() - t0, 1)
p = out.get("plano") or {}
c = out.get("compra") or {}
reg |= {
    "plano": {"titulo": p.get("titulo"), "ano": p.get("ano"), "componente": p.get("componente"),
              "habilidades": p.get("habilidades")},
    "pedido_compra": {k: out.get("pedido_compra", {}).get(k) for k in ("itens", "habilidades_plano", "alunos",
                                                                         "prazo_max_dias", "cep")},
    "trajetoria": out.get("trajetoria"),
    "compra": {"status": c.get("status"), "total_brl": c.get("total_brl"), "habilidades_plano": c.get("habilidades_plano"),
               "itens": [{"item_id": i["item_id"], "nome": i["nome"], "quantidade": i["quantidade"],
                          "habilidades_bncc": i.get("habilidades_bncc"), "vinculo_bncc": i.get("vinculo_bncc"),
                          "vencedora": i.get("vencedora")} for i in c.get("itens", [])],
               "alertas_bncc": c.get("alertas_bncc"), "politicas": c.get("politicas"),
               "explicacao": c.get("explicacao"), "fonte_explicacao": c.get("fonte_explicacao")},
}
destino.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"modo={modo} habilidades={p.get('habilidades')} itens={[(i['item_id'], i.get('habilidades_bncc')) for i in c.get('itens', [])]}"
      f" alertas={len(c.get('alertas_bncc') or [])} total={c.get('total_brl')} → {destino}")
