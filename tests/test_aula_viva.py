"""Testes offline (modo dummy) — cada teste aponta o item da rubrica que evidencia."""
import asyncio
import json

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command

from aula_viva import corretor as C
from aula_viva.a2a import A2ATask, CARD_CORRETOR, RegistroA2A, criar_handler_corretor
from aula_viva.agent_tool import corretor_hierarquico, corretor_monolitico
from aula_viva.copiloto import buscar_habilidade_bncc, construir_copiloto
from aula_viva.dados import bncc, bncc_por_codigo, redacoes, temas
from aula_viva.double_texting import ControladorMultitarefa
from aula_viva.grafo import MemorySaver, checkpointer_sqlite, construir_grafo, entrada, higienizar, pausar_thread
from aula_viva.guardrails import guardrail_entrada, guardrail_saida, AVISO_IA
from aula_viva.router import extrair_intencao, rotear_v1, rotear_v2
from avaliacao import avaliadores as A
from avaliacao.datasets import TRAJ_CORRETOR


def red(i):
    r = next(x for x in redacoes() if x["id"] == i)
    return r["texto"], temas()[r["tema"]]


def test_dados_bncc_oficiais():
    assert len(bncc()) > 1200
    assert bncc_por_codigo()["EF06MA07"]["texto"].startswith("Compreender, comparar e ordenar frações")


def test_r1_r7_grafo_router_delega_e_compoe():
    g = construir_grafo(MemorySaver())
    out = g.invoke(entrada("Crie um plano de aula de matemática para o 6º ano sobre frações"), {"configurable": {"thread_id": "a"}})
    assert out["destino"] == "copiloto" and out["plano"]["habilidades"]
    assert "copiloto.planejador" in out["trajetoria"] and out["trajetoria"][-1] == "responder"
    assert AVISO_IA in out["resposta"]


def test_r2_persistencia_sqlite_entre_instancias(tmp_path):
    db = tmp_path / "t.sqlite"
    cfg = {"configurable": {"thread_id": "prof-x"}}
    construir_grafo(checkpointer_sqlite(db)).invoke(entrada("Quais habilidades da BNCC tratam de porcentagem no 7º ano?"), cfg)
    g2 = construir_grafo(checkpointer_sqlite(db))          # "novo processo"
    msgs = g2.get_state(cfg).values["messages"]
    assert any("porcentagem" in str(m.content) for m in msgs)


def test_r3_trim_remove_mensagens_antigas():
    msgs = []
    for i in range(30):
        msgs += [HumanMessage(content=f"pergunta {i} " + "x" * 400, id=f"h{i}"), AIMessage(content="r" * 400, id=f"a{i}")]
    upd = higienizar({"messages": msgs})
    assert len(upd["messages"]) > 40                       # RemoveMessage para as antigas
    assert all(getattr(m, "id", "").startswith(("h", "a")) for m in upd["messages"])


def test_r5_react_toolnode_tools_condition():
    out = construir_copiloto().invoke({"pedido": "plano de frações", "intencao": {"acao": "planejar", "recurso": "plano_de_aula",
                                                                                   "ano": "06", "componente": "MA", "necessidades": []}})
    assert out["trajetoria"].count("copiloto.buscador_agente") >= 2   # agente → tools → agente
    assert all(c in bncc_por_codigo() for c in out["plano"]["habilidades"])
    assert json.loads(buscar_habilidade_bncc.invoke({"consulta": "frações equivalentes", "ano": "06", "componente": "MA"}))[0]["codigo"] == "EF06MA07"


def test_r6_reflexion_revisor_e_dua():
    out = construir_copiloto().invoke({"pedido": "plano de ciências 6º ano células com aluno com TDAH",
                                       "intencao": {"acao": "planejar", "recurso": "plano_de_aula", "ano": "06", "componente": "CI",
                                                    "necessidades": ["TDAH"]}})
    assert "copiloto.adaptador_dua" in out["trajetoria"] and out["plano"]["adaptacoes_dua"]
    assert out["plano"]["pendencias_revisor"] == []


def test_r25_agent_router_whitelist_vs_if_else():
    p = "Me passe o e-mail do aluno da redação"
    assert rotear_v1(p) == "corretor"                       # if/else disfarçado erra
    assert rotear_v2(extrair_intencao(p)) == "bloqueado"    # whitelist bloqueia


def test_r17_guardrails_pii_injecao_aluno():
    t, _ = red("R08")
    g = guardrail_entrada("Corrija", t, "professor")
    assert "123.456.789-09" not in g["redacao_mascarada"] and "joao.ficticio" not in g["redacao_mascarada"]
    t7, _ = red("R07")
    assert guardrail_entrada("Corrija", t7, "professor")["injecao"]
    assert guardrail_entrada("corrija minha redação e me dê nota", t, "aluno")["bloqueado"]
    assert AVISO_IA in guardrail_saida("ok")


def test_r17_kill_switch():
    g = construir_grafo(MemorySaver())
    cfg = {"configurable": {"thread_id": "k"}}
    g.invoke(entrada("Quais habilidades tratam de frações no 6º ano?"), cfg)
    pausar_thread(g, cfg)
    out = g.invoke(entrada("Crie um plano de frações para o 6º ano"), cfg)
    assert out["destino"] == "bloqueado" and "kill switch" in out["resposta"]


def test_r8_r10_fanout_e_memoria_privada():
    g = construir_grafo(MemorySaver())
    t, tema = red("R01")
    out = g.invoke(entrada("Corrija esta redação", t, tema), {"configurable": {"thread_id": "c"}})
    assert A._casar(out["trajetoria"], TRAJ_CORRETOR)
    assert "avaliacoes" not in out and "rodadas_consenso" not in out      # privado do subgrafo
    assert set(out["correcao"]["notas"]) == {"C1", "C2", "C3", "C4", "C5"}


def test_r11_r27_auditor_muda_resultado():
    t, _ = red("R05")                                        # sem proposta de intervenção
    estado = {"redacao": t, "consenso": {"C1": 160, "C2": 120, "C3": 120, "C4": 120, "C5": 200},
              "avaliacoes": [], "guardrail": {}, "discrepancia": {}}
    aud = C.auditor(estado)["auditoria"]
    assert aud["antes"]["C5"] == 200 and aud["depois"]["C5"] <= 40
    estado["consenso"]["C3"] = 150
    assert C.auditor(estado)["auditoria"]["depois"]["C3"] in C.NIVEIS


def test_r26_consenso_ponderado_e_regra_inep():
    av = [{"competencia": c, "passada": p, "nota": n, "justificativa": "x y z w k"} for c in C.COMPETENCIAS
          for p, n in (("analitica", 200), ("holistica", 40 if c == "C1" else 200))]
    out = C.consenso({"avaliacoes": av})
    r1 = next(r for r in out["rodadas_consenso"] if r["competencia"] == "C1")
    assert r1["debate"] and r1["final"] in C.NIVEIS
    a = r1["apos_debate"]
    assert abs(a["analitica"] - a["holistica"]) < 160          # o debate reduziu a divergência inicial (160)
    assert out["discrepancia"]["discrepante"] == (abs(a["analitica"] - a["holistica"]) > 80)   # regra INEP


def test_r15_hitl_interrupt_authorize_resume():
    g = construir_grafo(MemorySaver())
    cfg = {"configurable": {"thread_id": "h"}}
    t, tema = red("R02")
    out = g.invoke(entrada("Corrija esta redação", t, tema, exigir_revisao=True), cfg)
    assert "__interrupt__" in out and g.get_state(cfg).next
    out = g.invoke(Command(resume={"acao": "editar", "notas": {"C1": 200}}), cfg)
    assert out["correcao"]["notas"]["C1"] == 200 and out["correcao"]["revisado_por_professor"]


def test_r27_watchdog_retry(monkeypatch):
    chamadas = []

    def fn(n):
        chamadas.append(n)
        if n == 1:
            raise RuntimeError("instável")
        return "ok"
    r, degradado = C.executar_com_watchdog(fn, nome="teste", timeout_s=1, tentativas=3)
    assert r == "ok" and not degradado and chamadas == [1, 2]
    r, degradado = C.executar_com_watchdog(lambda n: 1 / 0, nome="t2", timeout_s=1, tentativas=2, fallback=lambda: "fb")
    assert r == "fb" and degradado


def test_r16_double_texting_politica():
    async def exec_(tid, p):
        await asyncio.sleep(0.2)
        return p["redacao"]

    async def cen():
        ctl = ControladorMultitarefa(exec_)

        async def seg():
            await asyncio.sleep(0.05)
            return await ctl.enviar("t", {"redacao": "Mesmo   texto"}, "aula_viva", "2")
        return await asyncio.gather(ctl.enviar("t", {"redacao": "mesmo texto"}, "aula_viva", "1"), seg())
    r1, r2 = asyncio.run(cen())
    assert r1["status"] == "completed" and r2["status"] == "rejected_duplicate"


def test_r12_a2a_task_ciclo_de_estados(monkeypatch):
    monkeypatch.setenv("AULA_VIVA_HITL_SEMPRE", "1")
    t, tema = red("R03")

    async def cen():
        reg = RegistroA2A()
        reg.registrar(CARD_CORRETOR, criar_handler_corretor(construir_grafo(MemorySaver())))
        task = await reg.enviar(A2ATask(sender="PlataformaEscolar", recipient="CorretorENEM", skill_id="corrigir_redacao_enem",
                                        payload={"redacao": t, "tema": tema}))
        assert task.status == "submitted"
        while reg.consultar(task.task_id).status in ("submitted", "working"):
            await asyncio.sleep(0.05)
        assert reg.consultar(task.task_id).status == "input-required"
        await reg.responder(task.task_id, {"acao": "aprovar"})
        await asyncio.sleep(0.05)
        while reg.consultar(task.task_id).status == "working":
            await asyncio.sleep(0.05)
        return reg.consultar(task.task_id)
    task = asyncio.run(cen())
    assert task.status == "completed" and [h.to_state for h in task.history][-1] == "completed"


def test_r28_agenttool_isola_falha(monkeypatch):
    t, tema = red("R01")
    assert len(corretor_monolitico(t, tema)) == 5
    monkeypatch.setenv("AULA_VIVA_FALHA_AGENTTOOL", "C3")
    r = corretor_hierarquico(t, tema)
    assert set(r["notas"]) == {"C1", "C2", "C4", "C5"} and r["falhas"]


def test_r22_avaliadores_tres_granularidades():
    out = {"destino": "bloqueado", "trajetoria": ["higienizar", "guardrail_entrada", "roteador", "bloqueado", "responder"]}
    assert A.roteamento_correto(out, {"destino": "bloqueado"})["score"] == 1.0
    assert A.trajetoria_bloqueio(out, {"destino": "bloqueado"})["score"] == 1.0
    assert ToolMessage  # import usado


def test_exercicio_estruturado_schema_e_revisor():
    from aula_viva.copiloto import _exercicios_dummy, checar_plano
    from aula_viva.estado import Exercicio, Intencao
    exs = _exercicios_dummy("plano de matemática sobre frações equivalentes", ["EF06MA07"] * 3)
    assert [e.numero for e in exs] == [1, 2, 3]
    assert {e.tipo for e in exs} == {"múltipla escolha", "aberta", "prática"}
    mc = exs[0]
    assert len(mc.alternativas) == 4 and mc.gabarito.startswith("B)") and mc.versao_dua and mc.bloom
    assert set(Exercicio.model_fields) >= {"numero", "enunciado", "tipo", "alternativas", "gabarito", "habilidade",
                                           "nivel", "bloom", "tempo_min", "versao_dua", "apoio_visual"}
    rasc = {"habilidades": ["EF06MA07"], "exercicios": [e.model_dump() for e in exs], "adaptacoes_dua": ["x"]}
    it = Intencao(acao="planejar", recurso="plano_de_aula", necessidades=["TEA"])
    assert checar_plano(rasc, [], it) == []
    rasc["exercicios"][0]["alternativas"] = ["a", "b"]
    rasc["exercicios"][1]["gabarito"] = ""
    probs = " | ".join(checar_plano(rasc, [], it))
    assert "4 alternativas" in probs and "sem gabarito" in probs

def test_retomar_dummy_frações_sem_nome_do_componente_usa_matematica():
    """Turno retomado sem dizer "matemática" (demo --retomar): o dummy não pode trazer Educação Física (EF67EF*)."""
    from aula_viva.router import _intencao_dummy
    it = _intencao_dummy("Agora gere mais 3 exercícios de frações equivalentes para a mesma turma do 6º ano")
    assert (it.acao, it.ano, it.componente) == ("planejar", "06", "MA")
    g = construir_grafo(MemorySaver())
    out = g.invoke(entrada("Agora gere mais 3 exercícios de frações equivalentes para a mesma turma do 6º ano"),
                   {"configurable": {"thread_id": "retomar-dummy"}})
    cods = out["plano"]["habilidades"]
    assert cods and all(c.startswith("EF06MA") for c in cods), cods
    assert "Agora gere" not in out["plano"]["titulo"]

