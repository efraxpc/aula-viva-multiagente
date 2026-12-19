"""Benchmark de double-texting (R16), como na Aula 5: o professor envia um pedido e, 0,5 s depois, um segundo
na MESMA thread. Compara reject × enqueue × interrupt × política Aula Viva, e o caso "mesma redação 2×".
Usa executor simulado (latência fixa) para isolar o efeito da estratégia — determinístico e sem custo.

    uv run python scripts/benchmark_double_texting.py   → docs/evidencias/double_texting.json
"""
import asyncio
import json
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from aula_viva.double_texting import ControladorMultitarefa  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent
LAT = 1.5   # latência simulada de uma correção (s)


async def executor_fake(chamadas: list):
    async def _exec(thread_id, pedido):
        chamadas.append(pedido.get("rotulo"))
        await asyncio.sleep(LAT)
        return {"ok": pedido.get("rotulo")}
    return _exec


async def cenario(estrategia, p1, p2):
    chamadas: list = []
    ctl = ControladorMultitarefa(await executor_fake(chamadas))
    t0 = time.time()

    async def segundo():
        await asyncio.sleep(0.5)
        return await ctl.enviar("prof-1", p2, estrategia, "pedido2")

    r1, r2 = await asyncio.gather(ctl.enviar("prof-1", p1, estrategia, "pedido1"), segundo())
    return {"estrategia": estrategia, "pedido1": r1["status"], "pedido2": r2["status"],
            "execucoes_llm": len(chamadas), "tempo_total_s": round(time.time() - t0, 2), "log": ctl.log}


async def main():
    red = "A desinformação entre jovens... (mesmo texto)"
    resultados = []
    for est in ("reject", "enqueue", "interrupt", "aula_viva"):
        resultados.append(await cenario(est, {"rotulo": "corrigir R01", "redacao": red + " v1"},
                                        {"rotulo": "plano 6º ano", "pedido": "plano"}))
    for est in ("enqueue", "aula_viva"):
        r = await cenario(est, {"rotulo": "corrigir R01", "redacao": red}, {"rotulo": "corrigir R01 (reenvio)", "redacao": red})
        r["estrategia"] += " (mesma redação 2×)"
        resultados.append(r)
    for r in resultados:
        print(f"{r['estrategia']:<32} p1={r['pedido1']:<20} p2={r['pedido2']:<20} execuções={r['execucoes_llm']} t={r['tempo_total_s']}s")
    (RAIZ / "docs/evidencias").mkdir(parents=True, exist_ok=True)
    (RAIZ / "docs/evidencias/double_texting.json").write_text(json.dumps(resultados, indent=2, ensure_ascii=False), encoding="utf-8")


asyncio.run(main())
