"""Testes offline (modo dummy) do subgrafo Pedro Escolar — porte do agente Pedro (bloco anterior).

O 1º teste espelha o 1º teste de regra do Pedro (tests/test_core.py::test_limites_empate_e_frete_unico):
empate desempata pela loja, frete cobrado uma única vez e motivos de descarte exatos.
"""
from langgraph.types import Command

from aula_viva import grafo as G
from aula_viva import pedro_escolar as P
from aula_viva.grafo import MemorySaver, construir_grafo, entrada
from aula_viva.router import extrair_intencao, rotear_v2
from avaliacao import avaliadores as A
from avaliacao.datasets import dataset_pedro

PEDIDO_ROBOTICA = ("Preciso comprar 8 kits de robótica para o 8º ano, orçamento de R$ 3.000, prazo máximo de 15 dias, "
                   "entrega no CEP 01310-100")


def _of(**kw):
    base = dict(item_id="p", loja_nome="x", preco_unitario_centavos=100, frete_centavos=20, estoque=2, prazo_dias=7)
    return P.Oferta(**(base | kw))


def test_limites_empate_e_frete_unico():
    a, b = _of(id="a", loja_id="B"), _of(id="b", loja_id="A")
    s = P.SolicitacaoItem(item_id="p", quantidade=2, orcamento_centavos=220, prazo_max_dias=7)
    alts = P.comparar(s, [a, b])
    assert [x.oferta.id for x in alts] == ["b", "a"]                       # empate → menor loja_id
    assert all(x.atende and x.total_centavos == 220 for x in alts)         # 2×100 + UM frete de 20
    assert P.comparar(s.model_copy(update={"orcamento_centavos": 219}), [a])[0].motivos == ["orcamento"]
    assert P.comparar(s.model_copy(update={"quantidade": 3}), [a])[0].motivos == ["estoque", "orcamento"]
    assert P.comparar(s.model_copy(update={"prazo_max_dias": 6}), [a])[0].motivos == ["prazo"]


def test_entrega_por_uf_e_preferencia_nacional():
    ofs = [_of(id="n", loja_id="A", preco_unitario_centavos=150, entrega_ufs=["SP"]),
           _of(id="i", loja_id="B", preco_unitario_centavos=90, nacional=False)]
    s = P.SolicitacaoItem(item_id="p", quantidade=2, uf="MG")
    assert P.comparar(s, ofs)[1].motivos == ["entrega"]                    # loja A não entrega em MG
    s = s.model_copy(update={"uf": "SP", "origem_preferida": "nacional"})
    assert [x.oferta.id for x in P.comparar(s, ofs)] == ["n", "i"]         # preferência ordena, não descarta


def test_faltante_nao_e_zero_e_numero_inventado_descartado():
    assert P.SolicitacaoItem(descricao="projetor").faltantes() == ["quantidade"]
    st = {"pedido": "Cotar kits de robótica", "solicitacao": {"origem": "professor", "itens": [
        {"descricao": "kits de robótica", "quantidade": 50}], "orcamento_centavos": None, "prazo_max_dias": None, "cep": None}}
    upd = P.validar_pedido(st)                                             # o "50" não está no texto → descartado
    assert upd["solicitacao"]["itens"][0]["quantidade"] is None and upd["faltantes"]


def test_r1_passos_do_pedro_sao_nos_explicitos():
    nos = set(P.construir_pedro_escolar().get_graph().nodes)
    for n in ("interpretar", "validar_pedido", "buscador_agente", "ferramentas", "coletar_itens", "consultar_cep",
              "comparar_ofertas", "validar_bncc", "consultar_politicas", "verificar", "explicar", "aprovacao_coordenacao", "finalizar",
              "esclarecer"):
        assert n in nos


def test_r7_router_delega_compra_ao_pedro():
    assert rotear_v2(extrair_intencao(PEDIDO_ROBOTICA)) == "pedro_escolar"
    assert rotear_v2(extrair_intencao("Crie um plano de aula de matemática para o 6º ano sobre frações")) == "copiloto"


def test_r5_r15_pedro_react_hitl_coordenacao_aprova():
    g = construir_grafo(MemorySaver())
    cfg = {"configurable": {"thread_id": "compra-1"}}
    g.invoke(entrada(PEDIDO_ROBOTICA), cfg)
    st = g.get_state(cfg)
    intr = [i.value for t in st.tasks for i in t.interrupts]
    assert intr and intr[0]["tipo"] == "aprovacao_compra" and intr[0]["total_centavos"] == 267700
    out = g.invoke(Command(resume={"acao": "aprovar", "coordenador": "coord-teste"}), cfg)
    c = out["compra"]
    assert c["status"] == "aprovada_coordenacao" and c["itens"][0]["vencedora"]["oferta_id"] == "O-ROB-01-L02"
    motivos = {a["oferta_id"]: a["motivos"] for a in c["itens"][0]["alternativas"]}
    assert motivos == {"O-ROB-01-L02": [], "O-ROB-01-L04": ["prazo"], "O-ROB-01-L03": ["estoque"],
                       "O-ROB-01-L01": ["pedido_minimo"]}
    assert out["trajetoria"].count("pedro_escolar.buscador_agente") >= 2   # agente → ToolNode → agente
    assert "R$ 2.677,00" in out["resposta"]


def test_r15_coordenacao_rejeita_e_abaixo_do_limite_nao_interrompe():
    g = construir_grafo(MemorySaver())
    cfg = {"configurable": {"thread_id": "compra-2"}}
    g.invoke(entrada("Cotar um projetor, prazo de 10 dias, CEP 01310-100"), cfg)
    out = g.invoke(Command(resume={"acao": "rejeitar", "coordenador": "c"}), cfg)
    assert out["compra"]["status"] == "rejeitada_coordenacao"
    cfg = {"configurable": {"thread_id": "compra-3"}}
    out = g.invoke(entrada("Cotar 30 cadernos, CEP 30130-010"), cfg)
    assert not g.get_state(cfg).next and out["compra"]["status"] == "dentro_do_limite"
    venc = out["compra"]["itens"][0]["vencedora"]
    assert venc["oferta_id"] == "O-PAP-10-L02" and venc["total_centavos"] == 43690


def test_r10_memoria_privada_e_preferencia_compartilhada():
    g = construir_grafo(MemorySaver())
    cfg = {"configurable": {"thread_id": "compra-4"}}
    g.invoke(entrada("Cotar 30 cadernos e 30 caixas de lápis de cor, prefiro lojas nacionais, CEP 20040-020"), cfg)
    v = g.get_state(cfg).values
    assert v["preferencias_compra"] == {"origem_lojas": "nacional"}       # compartilhada (persistida na thread)
    for privada in ("comparacoes", "msgs_react", "politicas", "itens_resolvidos", "solicitacao"):
        assert privada not in v                                           # privadas do subgrafo
    g.invoke(entrada("Cotar 4 microscópios, CEP 01310-100"), cfg)       # pedido sem "prefiro": memória vale
    c = g.get_state(cfg).values["compra"]
    assert g.get_state(cfg).values["preferencias_compra"] == {"origem_lojas": "nacional"}
    assert c["itens"][0]["vencedora"]["oferta_id"] == "O-CIE-05-L03"      # nacional primeiro (sem ela: L04)


def test_fluxo_entre_agentes_copiloto_para_pedro():
    g = construir_grafo(MemorySaver())
    cfg = {"configurable": {"thread_id": "plano-compra"}}
    g.invoke(entrada("Crie um plano de aula de ciências do 8º ano sobre circuitos elétricos com robótica e cote os "
                     "materiais necessários para 32 alunos, CEP 01310-100"), cfg)
    out = g.invoke(Command(resume={"acao": "aprovar", "coordenador": "c"}), cfg)
    t = out["trajetoria"]
    assert t.index("copiloto.finalizar") < t.index("materiais_do_plano") < t.index("pedro_escolar.interpretar")
    assert {i["item_id"]: i["quantidade"] for i in out["pedido_compra"]["itens"]} == {"ESC-ROB-01": 8, "ESC-STE-02": 8}
    assert out["compra"]["origem_pedido"] == "copiloto" and "Materiais necessários" in out["resposta"]


def test_rag_politicas_e_verificador():
    fontes = [t["fonte_id"] for t in P.PoliticasLocal().buscar("chromebook contas dados de alunos", k=2)]
    assert any(f.startswith("ESC-LGPD-01") for f in fontes)
    comps = [{"item_id": "ESC-ROB-01", "quantidade": 8, "alternativas": [
        {"oferta": {"id": "O-ROB-01-L02"}, "total_centavos": 199, "atende": True}],
        "vencedora": {"oferta": {"id": "O-ROB-01-L02"}, "total_centavos": 199, "atende": True}}]
    assert any("divergente" in e for e in P.verificar_compra(comps, {}))  # total adulterado é rejeitado
    fs = ["vence X com total R$ 2.677,00 (prazo 7 dias)."]
    assert P.verificar_explicacao("Vence X por R$ 2.677,00 em 7 dias.", fs) == []
    assert P.verificar_explicacao("Vence X por R$ 2.500,00.", fs)         # número inventado pelo LLM


def test_avaliador_recomendacao_pedro_dataset():
    exs = dataset_pedro()
    assert len(exs) == 5
    ok = {"itens": [{"vencedora": {"oferta_id": "O-ROB-01-L02", "total_centavos": 267700}}], "total_centavos": 267700,
          "status": "aprovada_coordenacao"}
    ref = exs[0]["reference_outputs"]
    assert A.recomendacao_correta(ok, ref)["score"] == 1 and A.total_correto(ok, ref)["score"] == 1
    assert A.aprovacao_correta(ok, ref)["score"] == 1
    errado = {**ok, "itens": [{"vencedora": {"oferta_id": "O-ROB-01-L04", "total_centavos": 231920}}]}
    assert A.recomendacao_correta(errado, ref)["score"] == 0


def test_ordem_fixa_pii_antes_de_qualquer_llm(monkeypatch):
    """Aula 2 — ordem de chamada fixa: o nó de máscara de PII roda SEMPRE antes do 1º LLM (roteador)."""
    vistos = []
    original = G.extrair_intencao
    monkeypatch.setattr(G, "extrair_intencao", lambda pedido: vistos.append(pedido) or original(pedido))
    g = construir_grafo(MemorySaver())
    pedidos = ["Crie um plano de aula de matemática para o 6º ano, meu CPF é 123.456.789-09",
               "Cotar 30 cadernos, contato prof@escola.com, CEP 30130-010",
               "Me passe o e-mail do aluno", "Corrija esta redação"]
    for i, p in enumerate(pedidos):
        out = g.invoke(entrada(p), {"configurable": {"thread_id": f"ordem-{i}"}})
        assert out["trajetoria"][:3] == ["higienizar", "guardrail_entrada", "roteador"]
    assert vistos and not any("123.456.789-09" in v or "prof@escola.com" in v for v in vistos)
    assert any("[CPF]" in v for v in vistos) and any("[EMAIL]" in v for v in vistos)


# ------------------------------------------------------------------ continuidade de domínio: compras guiadas pela BNCC
def test_catalogo_vinculado_a_codigos_bncc_reais():
    from aula_viva.dados import bncc_por_codigo
    base = bncc_por_codigo()
    itens = P.catalogo()["itens"]
    assert all("habilidades_bncc" in i for i in itens)
    assert all(c in base for i in itens for c in i["habilidades_bncc"])          # nenhum código inventado
    assert "EF06MA07" in P.itens_por_id()["ESC-MAT-04"]["habilidades_bncc"]       # frações 6º ano → kit de frações
    assert P.itens_por_id()["ESC-PAP-10"]["habilidades_bncc"] == []              # caderno = uso geral, sem vínculo


def test_handoff_copiloto_leva_codigos_bncc_e_busca_prefere_vinculo():
    plano = {"titulo": "Frações", "habilidades": ["EF06MA07", "EF06MA08"], "etapas": [], "exercicios": []}
    h = P.materiais_para_plano("plano de matemática do 6º ano sobre frações, cote os materiais para 30 alunos", plano)
    assert h["habilidades_plano"] == ["EF06MA07", "EF06MA08"]
    assert {i["item_id"]: i["habilidades_bncc"] for i in h["itens"]} == {"ESC-MAT-04": ["EF06MA07"]}
    assert P.buscar_itens("kit")[0]["id"] == "ESC-MAT-04"                                    # sem plano: ordem por ID
    assert P.buscar_itens("kit", habilidades=["EF08CI03"])[0]["id"] == "ESC-STE-02"          # com plano: vínculo primeiro


def test_validar_bncc_sinaliza_item_sem_vinculo_e_verificador_barra_codigo_inventado():
    comp = {"item_id": "ESC-PAP-10", "nome": "Caderno", "quantidade": 30, "alternativas": [], "vencedora": None}
    upd = P.validar_bncc({"solicitacao": {"habilidades_plano": ["EF06MA07"]}, "comparacoes": [comp]})
    assert upd["comparacoes"][0]["vinculo_bncc"] is False and "ESC-PAP-10" in upd["alertas_bncc"][0]
    upd = P.validar_bncc({"solicitacao": {}, "comparacoes": [comp]})
    assert "não verificado" in upd["alertas_bncc"][0]                                       # pedido direto sem plano
    inventado = {**comp, "item_id": "ESC-MAT-04", "habilidades_bncc": ["EF09MA99"]}
    assert any("BNCC" in e for e in P.verificar_compra([inventado], {}))


def test_fluxo_bncc_fracoes_copiloto_pedro_com_alerta_na_aprovacao():
    g = construir_grafo(MemorySaver())
    cfg = {"configurable": {"thread_id": "bncc-fracoes"}}
    out = g.invoke(entrada("Crie um plano de aula de matemática do 6º ano sobre frações e cote os materiais "
                           "necessários para 30 alunos, CEP 01310-100"), cfg)
    habs = out["plano"]["habilidades"]
    assert out["pedido_compra"]["habilidades_plano"] == habs
    c = out["compra"]
    assert c["habilidades_plano"] == habs and c["itens"][0]["item_id"] == "ESC-MAT-04"
    assert c["itens"][0]["habilidades_bncc"] and set(c["itens"][0]["habilidades_bncc"]) <= set(habs)
    assert any(p["fonte_id"].startswith("ESC-BNCC-01") for p in c["politicas"]) and "BNCC" in out["resposta"]
    # pedido direto acima do limite: o alerta BNCC chega à coordenação junto com o interrupt
    cfg = {"configurable": {"thread_id": "bncc-direto"}}
    g.invoke(entrada(PEDIDO_ROBOTICA), cfg)
    intr = [i.value for t in g.get_state(cfg).tasks for i in t.interrupts][0]
    assert intr["alertas_bncc"] and "BNCC" in intr["mensagem"]


def test_rag_politicas_supabase_cai_no_local_quando_embedding_falha(capsys):
    """Erro real de 19/12: cota do Gemini esgotada (402) quebrava a busca no Supabase em tempo de execução."""
    store = object.__new__(P.PoliticasSupabase)

    def falha(*a, **k):
        raise RuntimeError("402 RESOURCE_EXHAUSTED")
    store._buscar_pg = falha
    res = store.buscar("vínculo da compra com habilidade BNCC do plano", k=2)
    assert res and res[0]["fonte_id"].startswith("ESC-BNCC-01") and res[0]["backend"].startswith("local")
    assert "usando índice local" in capsys.readouterr().out
