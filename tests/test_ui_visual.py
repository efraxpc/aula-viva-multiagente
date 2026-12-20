"""Testes das visualizações (funções puras de aula_viva/ui_visual.py), sem Streamlit."""
from aula_viva import ui_visual as vis

RODADAS = [
    {"competencia": "C1", "inicial": {"analitica": 40, "holistica": 160}, "debate": True, "final": 80, "pesos": {}},
    {"competencia": "C2", "inicial": {"analitica": 120, "holistica": 200}, "debate": True, "final": 160, "pesos": {}},
    {"competencia": "C3", "inicial": {"analitica": 120, "holistica": 120}, "debate": False, "final": 120, "pesos": {}},
    {"competencia": "C4", "inicial": {"analitica": 160, "holistica": 200}, "debate": False, "final": 160, "pesos": {}},
    {"competencia": "C5", "inicial": {"analitica": 80, "holistica": 80}, "debate": False, "final": 80, "pesos": {}},
]


def test_divergencia_regra_inep():
    linhas = vis.dados_competencias(RODADAS)
    div = vis.resumo_divergencia(linhas)
    assert [l["comp"] for l in linhas if l["discrepante"]] == ["C1"]          # |40−160| = 120 > 80
    assert div["dif_total"] == 240 and div["total_discrepante"] and div["debates"] == ["C1", "C2"]
    spec = vis.grafico_competencias(linhas).to_dict()
    assert any(l.get("mark", {}).get("color") == vis.COR["alerta"] for l in spec["layer"])   # faixa vermelha


def test_faixas_e_gauge():
    assert vis.faixa(1000)[0] == vis.faixa(900)[0] == "Excelente"
    assert vis.faixa(899)[0] == "Muito bom" and vis.faixa(0)[0] == "Em desenvolvimento"
    h = vis.html_gauge(760, "x")
    assert "Bom" in h and "av-g-on" in h and "width:76.0%" in h


def test_checklist_auditor_hitl_quem_quando():
    linhas = vis.dados_competencias(RODADAS)
    notas = {r["competencia"]: r["final"] for r in RODADAS}
    dev = "\n".join(f"{c} ({n}/200): ok" for c, n in notas.items())
    itens = vis.checklist_auditor(notas=notas, total=sum(notas.values()), achados=[], linhas=linhas, devolutiva=dev,
                                  decisao={"acao": "aprovar", "professor": "prof", "quando": "19/12 10:00:00"}, pendente=False)
    por = {i["titulo"]: i for i in itens}
    assert por["Regra de discrepância do INEP"]["estado"] == "alerta"
    assert por["Coerência nota × devolutiva"]["estado"] == "ok"
    assert "prof aprovou em 19/12 10:00:00" in por["Decisão humana (HITL)"]["detalhe"]


def test_dividir_devolutiva_por_competencia():
    txt = "Olá!\n\n* C1 (120/200): revise.\n* C2 (160/200): bom.\n* C3 (120/200): a\n* C4 (160/200): b\n* C5 (80/200): c\n\nContinue!"
    abertura, partes, fecho = vis.dividir_devolutiva(txt)
    assert abertura == "Olá!" and list(partes) == vis.COMPETENCIAS and partes["C1"].startswith("C1 (120/200)")
    assert fecho == "Continue!"


def test_lojas_ordenadas_e_escolhida():
    item = {"vencedora": {"oferta_id": "B"}, "alternativas": [
        {"oferta_id": "A", "loja": "L1", "total_brl": "R$ 2.792,00", "atende": False, "motivos": ["prazo"]},
        {"oferta_id": "B", "loja": "L2", "total_centavos": 267700, "total_brl": "R$ 2.677,00", "atende": True, "motivos": []}]}
    d = vis.dados_lojas(item)
    assert [x["loja"] for x in d] == ["L2", "L1"] and d[0]["estado"] == "Escolhida" and d[1]["total"] == 2792.0
    assert vis.grafico_lojas(d, 300000).to_dict()["layer"][2]["mark"]["type"] == "rule"      # linha do orçamento


def test_cartoes_do_chat():
    h = vis.html_notas_chips({"C1": 200, "C2": 120, "C3": 80, "C4": 160, "C5": 40})
    assert h.count('class="av-nota"') == 5 and "#C0392B" in h and "width:100%" in h
    item = {"quantidade": 8, "nome": "Kit robótica", "vencedora": {"loja": "Loja A", "total_brl": "R$ 2.400,00",
                                                                   "prazo_dias": 7, "oferta_id": "o1"},
            "alternativas": [{"oferta_id": "o1", "loja": "Loja A", "total_centavos": 240000, "atende": True},
                             {"oferta_id": "o2", "loja": "Loja B", "total_centavos": 260000, "atende": True},
                             {"oferta_id": "o3", "loja": "Loja C", "total_centavos": 200000, "atende": False}]}
    o = vis.html_oferta(item)
    assert "Loja A" in o and "R$ 200,00 a menos que Loja B" in o and "1 descartada" in o
    ex = vis.html_resumo_exercicios([{"numero": 1, "habilidade": "EF06MA07", "nivel": "fácil", "enunciado": "x " * 200}])
    assert "EF06MA07" in ex and "…" in ex


def test_resultado_estruturado_por_rota():
    from aula_viva.grafo import resultado_estruturado
    r = resultado_estruturado({"destino": "corretor", "correcao": {"notas": {"C1": 200}, "total": 200}, "resposta": "t"})
    assert r["agente"] == "corretor" and r["correcao"]["total"] == 200 and "IA" in r["aviso"]
    assert resultado_estruturado({"destino": "bloqueado", "resposta": "não"})["agente"] == "bloqueado"
    assert resultado_estruturado({"destino": "corretor", "correcao": {}, "resposta": "t"})["agente"] == "outro"


def test_chips_bncc_na_oferta_do_pedro():
    item = {"quantidade": 15, "nome": "Kit de frações", "habilidades_bncc": ["EF06MA07"],
            "vencedora": {"oferta_id": "O1", "loja": "Loja A", "total_brl": "R$ 468,40", "prazo_dias": 5},
            "alternativas": [{"oferta_id": "O1", "loja": "Loja A", "total_centavos": 46840, "total_brl": "R$ 468,40",
                              "atende": True, "motivos": []}]}
    assert 'class="av-bncc">EF06MA07' in vis.html_oferta(item, com_plano=True)
    assert "av-of-bncc" not in vis.html_oferta(item)                                   # sem plano informado: sem linha
    sem = vis.html_oferta({**item, "habilidades_bncc": []}, com_plano=True)
    assert "av-bncc-alerta" in sem and "Sem vínculo" in sem
    assert "não verificado" in vis.html_chips_bncc([], com_plano=False)
