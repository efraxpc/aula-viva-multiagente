"""Demonstração A2A (R12): PlataformaEscolar ⇄ CorretorENEM com Task assíncrona e input-required (HITL).

    uv run python scripts/demo_a2a.py            # real (Gemini) ou dummy (AULA_VIVA_LLM=dummy)
Saída: docs/evidencias/a2a_task.json (Task completa com histórico de transições) + agent cards em a2a/.
"""
import asyncio
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from aula_viva.a2a import A2ATask, CARD_COPILOTO, CARD_CORRETOR, RegistroA2A, criar_handler_corretor, exportar_cards  # noqa: E402
from aula_viva.dados import redacoes, temas  # noqa: E402
from aula_viva.grafo import MemorySaver, construir_grafo  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent


async def main():
    exportar_cards(RAIZ / "a2a")
    reg = RegistroA2A()
    grafo = construir_grafo(MemorySaver())
    reg.registrar(CARD_CORRETOR, criar_handler_corretor(grafo))
    reg.registrar(CARD_COPILOTO, lambda t: None)

    # 1) Discovery por tag
    achados = reg.descobrir("redacao")
    print("[PlataformaEscolar] descoberta tag=redacao →", [c.name for c in achados])
    alvo = achados[0]
    skill = alvo.skills[0].id

    # 2) tasks/send assíncrono (retorna submitted na hora)
    red = next(r for r in redacoes() if r["id"] == "R05")
    task = await reg.enviar(A2ATask(sender="PlataformaEscolar", recipient=alvo.name, skill_id=skill,
                                    payload={"redacao": red["texto"], "tema": temas()[red["tema"]]}))
    print(f"[PlataformaEscolar] Task {task.task_id} enviada → status={task.status}")

    # 3) polling tasks/get enquanto a plataforma segue livre
    while reg.consultar(task.task_id).status in ("submitted", "working"):
        print(f"[PlataformaEscolar] polling… status={reg.consultar(task.task_id).status}")
        await asyncio.sleep(2)
    t = reg.consultar(task.task_id)
    if t.status == "input-required":
        print("[CorretorENEM] input-required:", json.dumps(t.clarification_prompt.get("notas_propostas"), ensure_ascii=False))
        print("[PlataformaEscolar] professor(a) revisou: aprova")
        await reg.responder(t.task_id, {"acao": "aprovar", "professor": "prof-demo"})
        await asyncio.sleep(0.1)
        while reg.consultar(task.task_id).status in ("submitted", "working"):
            await asyncio.sleep(1)
    t = reg.consultar(task.task_id)
    print(f"[PlataformaEscolar] status final={t.status} | nota={t.result and t.result['total']}")
    for h in t.history:
        print(f"   {h.from_state:>14} → {h.to_state:<15} {h.note}")
    (RAIZ / "docs/evidencias").mkdir(parents=True, exist_ok=True)
    d = t.model_dump()
    d["payload"] = {"tema": d["payload"].get("tema"), "redacao": "(omitida)"}
    (RAIZ / "docs/evidencias/a2a_task.json").write_text(json.dumps(d, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


if __name__ == "__main__":
    import os
    os.environ.setdefault("AULA_VIVA_HITL_SEMPRE", "1")   # garante a demonstração do input-required
    asyncio.run(main())
