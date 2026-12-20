"""R16 — política explícita de double texting e R18 — configuração do deploy LangGraph Platform."""
import asyncio
import json
import pathlib
import time

import pytest

from aula_viva import double_texting as dt

RAIZ = pathlib.Path(__file__).resolve().parent.parent
VALIDAS = {"reject", "enqueue", "interrupt", "rollback"}


def test_politica_declara_estrategia_valida_para_cada_caso():
    assert set(dt.POLITICA_DOUBLE_TEXTING) >= {"corretor_hitl", "assistente"}
    for caso, p in dt.POLITICA_DOUBLE_TEXTING.items():
        assert p.plataforma in VALIDAS, caso
        assert len(p.justificativa) > 40, caso


def test_escolhas_justificadas_por_caso():
    assert dt.estrategia_para("corretor_hitl") == "reject"       # HITL não pode ser atropelado
    assert dt.estrategia_para("assistente") == "enqueue"         # pedido do professor não se perde
    assert dt.kwargs_run("assistente") == {"multitask_strategy": "enqueue"}
    assert {p.plataforma for p in dt.POLITICA_DOUBLE_TEXTING.values()} == VALIDAS   # as 4 da plataforma usadas
    with pytest.raises(KeyError):
        dt.estrategia_para("caso_nao_declarado")


def test_tabela_para_ui():
    t = dt.tabela_politica()
    assert len(t) == len(dt.POLITICA_DOUBLE_TEXTING)
    assert {"caso", "multitask_strategy", "politica_app", "justificativa"} <= set(t[0])


def test_atraso_demo_configuravel(monkeypatch):
    monkeypatch.setenv("AULA_VIVA_ATRASO_S", "0.2")
    t0 = time.time()
    assert dt.atraso_demo() == 0.2 and time.time() - t0 >= 0.19
    monkeypatch.setenv("AULA_VIVA_ATRASO_S", "x")
    assert dt.atraso_demo() == 0.0


def _controlador():
    chamadas = []

    async def executar(th, pedido):
        chamadas.append(pedido["id"])
        await asyncio.sleep(0.05)
        return {"id": pedido["id"]}
    return dt.ControladorMultitarefa(executar), chamadas


def test_controlador_reject_enqueue_e_idempotencia():
    async def cenario():
        ctl, ch = _controlador()
        a = asyncio.create_task(ctl.enviar("t", {"id": 1}, "reject"))
        await asyncio.sleep(0.01)
        b = await ctl.enviar("t", {"id": 2}, "reject")
        await a
        assert b["status"] == "rejected" and ch == [1]
        ctl2, ch2 = _controlador()
        r = await asyncio.gather(ctl2.enviar("t", {"id": 1, "redacao": "Texto A"}, "aula_viva"),
                                 ctl2.enviar("t", {"id": 2, "redacao": "texto  a"}, "aula_viva"),
                                 ctl2.enviar("t", {"id": 3}, "aula_viva"))
        assert [x["status"] for x in r] == ["completed", "rejected_duplicate", "completed"]
        assert ch2 == [1, 3]       # mesma redação não gerou 2ª execução; pedido diferente foi enfileirado
    asyncio.run(cenario())


def test_langgraph_json_publica_todos_os_grafos():
    cfg = json.loads((RAIZ / "langgraph.json").read_text(encoding="utf-8"))
    assert set(cfg["graphs"]) == {"aula_viva", "copiloto", "corretor", "pedro_escolar"}
    demo = json.loads((RAIZ / "langgraph.demo.json").read_text(encoding="utf-8"))
    assert demo["graphs"] == cfg["graphs"] and demo["env"]["AULA_VIVA_LLM"] == "dummy"
    assert (RAIZ / "Dockerfile").read_text(encoding="utf-8").startswith("# Caminho de produção")


def test_servidor_exporta_grafos_compilados():
    from aula_viva import servidor
    for nome in ("grafo", "copiloto", "corretor", "pedro_escolar"):
        assert hasattr(getattr(servidor, nome), "invoke"), nome
