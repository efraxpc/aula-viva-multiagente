"""Subgrafo COPILOTO DO PROFESSOR — Plan-and-Execute + ReAct (ToolNode/tools_condition) + Reflexion.

    planejador ─► despachar ─┬─► buscador_agente ⇄ ferramentas (ReAct, tools_condition)
         ▲                   │          └─► coletar_habilidades ─► replanejar
         │                   ├─► gerador ─► replanejar
         │                   ├─► adaptador_dua ─► replanejar
         │                   ├─► revisor ─(crítica, ≤2 ciclos: Reflexion)─► gerador
         └──── replanejar ◄──┘          └─(aprovado)─► replanejar
                             └─► finalizar ─► END

Também expõe `plano_react_puro()` — o baseline ReAct (um agente com as mesmas tools que gera o plano
sozinho), usado na comparação ReAct × Plan-and-Execute (R6, scripts/experimento_react_vs_pe.py).
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage, AIMessage, HumanMessage, RemoveMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from pydantic import BaseModel, Field

from .dados import COMPONENTES, bncc_por_codigo, obter_store
from .estado import CopilotoState, Exercicio, Intencao, PlanoDeAula
from .llm import estruturado, gerar_texto, obter_llm


# ------------------------------------------------------------------ tools (ReAct)
@tool
def buscar_habilidade_bncc(consulta: str, ano: str | None = None, componente: str | None = None) -> str:
    """Busca habilidades da BNCC (Ensino Fundamental) por similaridade. `ano` com 2 dígitos ('06');
    `componente` em MA, LP, CI, HI, GE, AR, EF, LI, ER. Retorna JSON com codigo, texto e página do PDF oficial."""
    res = obter_store().buscar(consulta, k=4, ano=ano, componente=componente)
    return json.dumps([{k: r[k] for k in ("codigo", "texto", "pagina_pdf")} for r in res], ensure_ascii=False)


@tool
def consultar_codigo_bncc(codigo: str) -> str:
    """Confere se um código BNCC existe (ex.: EF06MA07) e devolve o texto oficial. Use para validar códigos."""
    h = bncc_por_codigo().get(codigo.strip().upper())
    return json.dumps(h, ensure_ascii=False) if h else json.dumps({"erro": f"código {codigo} não existe na BNCC"})


TOOLS = [buscar_habilidade_bncc, consultar_codigo_bncc]

PROMPT_BUSCADOR = (
    "Você é o Buscador de Habilidades BNCC. Use a ferramenta buscar_habilidade_bncc (passe ano e componente "
    "quando souber) e, se precisar, consultar_codigo_bncc. NUNCA invente códigos. Quando tiver de 2 a 4 "
    "habilidades pertinentes, responda listando apenas os códigos escolhidos e por quê, sem chamar tools."
)


# ------------------------------------------------------------------ Plan-and-Execute
class Plano(BaseModel):
    passos: list[str] = Field(description="Subconjunto ordenado de: buscar_habilidades, gerar_plano, adaptar_dua, revisar.")


def _intencao(state) -> Intencao:
    return Intencao(**state["intencao"]) if state.get("intencao") else Intencao(acao="planejar", recurso="plano_de_aula")


def planejador(state: CopilotoState) -> dict:
    it = _intencao(state)

    def _dummy():
        passos = ["buscar_habilidades"]
        if it.recurso == "habilidade_bncc" and it.acao == "consultar":
            return Plano(passos=passos)
        passos += ["gerar_plano"] + (["adaptar_dua"] if it.necessidades else []) + ["revisar"]
        return Plano(passos=passos)

    plano = estruturado(Plano, [
        SystemMessage(content="Você é o Planejador do Copiloto. Decomponha o pedido do professor em passos, "
                              "escolhendo só entre: buscar_habilidades, gerar_plano, adaptar_dua (só se houver TEA/TDAH/"
                              "dislexia), revisar. Pedido de mera consulta de habilidade = só buscar_habilidades."),
        HumanMessage(content=f"Pedido: {state['pedido']}\nIntenção: {it.model_dump_json()}")], _dummy, rapido=True)
    validos = [p for p in plano.passos if p in {"buscar_habilidades", "gerar_plano", "adaptar_dua", "revisar"}]
    if "buscar_habilidades" not in validos:
        validos.insert(0, "buscar_habilidades")
    return {"passos": validos, "passo_atual": 0, "ciclos_reflexao": 0, "trajetoria": ["copiloto.planejador"]}


ROTAS = {"buscar_habilidades": "buscador_agente", "gerar_plano": "gerador", "adaptar_dua": "adaptador_dua",
         "revisar": "revisor"}


def despachar(state: CopilotoState) -> str:
    i = state.get("passo_atual", 0)
    passos = state.get("passos", [])
    return ROTAS[passos[i]] if i < len(passos) else "finalizar"


def replanejar(state: CopilotoState) -> dict:
    """Replanner: avança o passo; se a busca não achou nada, insere UMA nova busca ampliada."""
    passos = list(state.get("passos", []))
    i = state.get("passo_atual", 0)
    upd: dict = {"passo_atual": i + 1, "trajetoria": ["copiloto.replanejar"]}
    if passos and i < len(passos) and passos[i] == "buscar_habilidades" and not state.get("habilidades") \
            and passos.count("buscar_habilidades") < 2:
        passos.insert(i + 1, "buscar_habilidades")
        upd["passos"] = passos
    return upd


# ------------------------------------------------------------------ ReAct explícito
def buscador_agente(state: CopilotoState) -> dict:
    it = _intencao(state)
    msgs = state.get("msgs_react") or []
    novo: list = []
    if not msgs:
        novo.append(HumanMessage(content=f"Pedido do professor: {state['pedido']}\nAno: {it.ano} | Componente: {it.componente}"))
        msgs = novo
    llm = obter_llm()
    if llm is None:  # dummy: 1ª volta chama a tool, 2ª encerra
        if not any(isinstance(m, ToolMessage) for m in msgs):
            consulta = re.sub(r"(?i)(crie|monte|faça|um|uma|plano de aula|para|alunos?|com|turma|de|sobre)\b", " ",
                              state["pedido"])
            ja_buscou = sum(isinstance(m, AIMessage) and m.tool_calls for m in msgs)
            args = {"consulta": consulta.strip()}
            if not ja_buscou:
                args |= {"ano": it.ano, "componente": it.componente}
            resp = AIMessage(content="", tool_calls=[{"name": "buscar_habilidade_bncc", "args": args,
                                                      "id": f"call_{uuid.uuid4().hex[:8]}"}])
        else:
            resp = AIMessage(content="Habilidades selecionadas a partir da busca.")
    else:
        resp = llm.bind_tools(TOOLS).invoke([SystemMessage(content=PROMPT_BUSCADOR), *msgs])
    return {"msgs_react": novo + [resp], "trajetoria": ["copiloto.buscador_agente"]}


def coletar_habilidades(state: CopilotoState) -> dict:
    achadas: dict[str, dict] = {h["codigo"]: h for h in state.get("habilidades") or []}
    base = bncc_por_codigo()
    for m in state.get("msgs_react") or []:
        if isinstance(m, ToolMessage):
            try:
                dados = json.loads(m.content if isinstance(m.content, str) else str(m.content))
            except json.JSONDecodeError:
                continue
            for h in dados if isinstance(dados, list) else [dados]:
                if isinstance(h, dict) and h.get("codigo") in base:
                    achadas.setdefault(h["codigo"], base[h["codigo"]])
    limpar = [RemoveMessage(id=m.id) for m in state.get("msgs_react") or [] if m.id]
    return {"habilidades": list(achadas.values())[:4], "msgs_react": limpar, "trajetoria": ["copiloto.coletar_habilidades"]}


# ------------------------------------------------------------------ gerador / DUA / revisor (Reflexion)
def _exercicios_dummy(pedido: str, cods: list[str]) -> list[Exercicio]:
    """Exercícios determinísticos (modo sem chave): 1 múltipla escolha, 1 aberta, 1 prática."""
    tema = re.split(r"(?i)\s+e\s+cot", re.sub(r"(?is).*\bsobre\s+", "", pedido).split(",")[0])[0].strip() or "o tema da aula"
    if "fra" in tema.lower():
        mc = ("Qual fração é equivalente a 1/2?", ["1/3", "2/4", "3/5", "2/3"], "B) 2/4 — multiplicando numerador e denominador por 2.",
              "Pinte metade da barra. Qual fração também é metade? (1/3, 2/4, 3/5 ou 2/3)", "Barras de fração lado a lado")
        ab = ("Explique, com suas palavras, por que 2/3 e 4/6 representam a mesma quantidade.",
              "Porque 4/6 é 2/3 com numerador e denominador multiplicados por 2; a pizza é dividida em mais partes, mas a parte pintada é a mesma.",
              "Olhe as duas pizzas. A parte pintada é igual? Escreva sim ou não e por quê.", "Duas pizzas desenhadas: 3 e 6 fatias")
        pr = ("Em duplas, dobre uma tira de papel em 2, 4 e 8 partes e registre três frações equivalentes a 1/2.",
              "1/2 = 2/4 = 4/8 (aceitar outras equivalências corretas registradas com a tira).",
              "1. Dobre a tira ao meio. 2. Dobre de novo. 3. Pinte metade. 4. Escreva as frações.", "Tiras de papel coloridas")
    else:
        mc = (f"Qual alternativa descreve corretamente uma ideia central sobre {tema}?",
              ["Uma ideia sem relação com o tema", f"A ideia principal estudada em {tema}", "Um exemplo incorreto", "Nenhuma das anteriores"],
              f"B) A ideia principal estudada em {tema}.", f"Leia as 4 frases. Marque a que fala de {tema}.", "Cartões com as 4 frases e imagens")
        ab = (f"Explique com suas palavras um exemplo do cotidiano relacionado a {tema}.",
              f"Resposta pessoal que relacione {tema} a uma situação real, usando o vocabulário da aula.",
              f"Pense em um exemplo de {tema} na sua casa. Escreva ou desenhe.", "Imagem de cena do cotidiano")
        pr = (f"Em duplas, produzam um pequeno cartaz que resuma {tema} com um exemplo e uma pergunta para a turma.",
              "Cartaz com conceito correto, exemplo pertinente e pergunta clara (avaliar com rubrica simples).",
              "1. Escolha um exemplo. 2. Desenhe. 3. Escreva uma pergunta.", "Modelo de cartaz com espaços marcados")
    dados = [("múltipla escolha", mc, "fácil", "compreender", 8), ("aberta", ab, "médio", "analisar", 12),
             ("prática", pr, "desafio", "aplicar", 15)]
    out = []
    for n, (tipo, d, nivel, bloom, tempo) in enumerate(dados):
        if tipo == "múltipla escolha":
            enun, alts, gab, dua, vis = d
        else:
            (enun, gab, dua, vis), alts = d, []
        out.append(Exercicio(numero=n + 1, enunciado=enun, tipo=tipo, alternativas=alts, gabarito=gab,
                             habilidade=cods[n], nivel=nivel, bloom=bloom, tempo_min=tempo, versao_dua=dua, apoio_visual=vis))
    return out


def normalizar_exercicios(rasc: dict) -> dict:
    """Numera os exercícios e garante campos coerentes (MC sem alternativas vira 'aberta')."""
    exs = []
    for i, e in enumerate(rasc.get("exercicios") or [], 1):
        e = dict(e)
        e["numero"] = i
        e["alternativas"] = [re.sub(r"^\s*[A-Da-d][\)\.]\s*", "", a) for a in e.get("alternativas") or []]
        if e.get("tipo") == "múltipla escolha" and len(e["alternativas"]) < 2:
            e["tipo"] = "aberta"
        exs.append(e)
    return {**rasc, "exercicios": exs}


def _plano_dummy(state, it: Intencao) -> PlanoDeAula:
    habs = state.get("habilidades") or []
    cods = [h["codigo"] for h in habs] or ["EF69LP07"]
    comp = COMPONENTES.get((it.componente or cods[0][4:6]), "Língua Portuguesa")
    ex = _exercicios_dummy(state["pedido"], (cods * 3)[:3])
    tema = re.split(r"(?i)\s+e\s+cot", re.sub(r"(?is).*\bsobre\s+", "", state["pedido"]).split(",")[0])[0].strip()
    m = re.search(r"(?i)\bexerc[ií]cios?\s+(?:de|sobre)\s+(.+?)(?:\s+para\b|$)", tema)
    if m:  # "Agora gere mais 3 exercícios de frações equivalentes para a mesma turma" → "frações equivalentes"
        tema = m.group(1).strip()
    titulo = f"Aula: {tema[:1].upper() + tema[1:]}" if tema and tema != state["pedido"] else f"Aula: {state['pedido'][:60]}"
    return PlanoDeAula(titulo=titulo, ano=it.ano or cods[0][2:4], componente=comp,
                       habilidades=cods, objetivos=[f"Desenvolver {c}: {bncc_por_codigo()[c]['texto'][:90]}..." for c in cods if c in bncc_por_codigo()],
                       etapas=["Abertura (10 min): problematização", "Desenvolvimento (30 min): atividade guiada em duplas",
                               "Fechamento (10 min): socialização e autoavaliação"], exercicios=ex)


def gerador(state: CopilotoState) -> dict:
    it = _intencao(state)
    habs = "\n".join(f"- {h['codigo']}: {h['texto']}" for h in state.get("habilidades") or [])
    criticas = "\n".join(state.get("criticas") or [])
    plano = estruturado(PlanoDeAula, [
        SystemMessage(content="Você é o Gerador de Planos de Aula. Use SOMENTE os códigos BNCC fornecidos. "
                              "Gere 3 a 5 exercícios, cada um ligado a um desses códigos, variando o tipo (múltipla escolha com 4 "
                              "alternativas, aberta, prática) e o nível (fácil/médio/desafio + verbo de Bloom). Para CADA "
                              "exercício preencha gabarito (MC: letra + resposta), tempo_min e versao_dua (mesma tarefa em "
                              "linguagem simples, frases curtas, um passo por linha) com apoio_visual. Português do Brasil."),
        HumanMessage(content=f"Pedido: {state['pedido']}\nHabilidades recuperadas:\n{habs}\n"
                             + (f"Críticas do revisor a corrigir:\n{criticas}" if criticas else ""))],
        lambda: _plano_dummy(state, it))
    rasc = normalizar_exercicios(plano.model_dump())
    if state.get("rascunho", {}).get("adaptacoes_dua") and not rasc.get("adaptacoes_dua"):
        rasc["adaptacoes_dua"] = state["rascunho"]["adaptacoes_dua"]
    return {"rascunho": rasc, "trajetoria": ["copiloto.gerador"]}


DUA_REGRAS = {
    "TEA": ["Instruções literais e numeradas, uma ação por frase", "Antecipar a rotina da aula com quadro visual",
            "Evitar metáforas/ironia nos enunciados"],
    "TDAH": ["Blocos curtos (≤10 min) com pausas ativas", "Checklist de etapas visível", "Feedback imediato a cada exercício"],
    "dislexia": ["Fonte sem serifa, espaçamento 1,5", "Leitura em voz alta do enunciado", "Avaliar conteúdo, não ortografia"],
}


def adaptador_dua(state: CopilotoState) -> dict:
    it = _intencao(state)
    rasc = dict(state.get("rascunho") or {})
    base = [a for n in it.necessidades for a in DUA_REGRAS.get(n, [])]
    extra = gerar_texto([SystemMessage(content="Especialista em DUA. Em até 3 linhas, sugira adaptações concretas "
                                               "para os exercícios abaixo considerando as necessidades citadas."),
                         HumanMessage(content=f"Necessidades: {it.necessidades}\nExercícios: {rasc.get('exercicios')}")],
                        lambda: "", rapido=True)
    rasc["adaptacoes_dua"] = base + ([extra.strip()] if extra.strip() else [])
    return {"rascunho": rasc, "trajetoria": ["copiloto.adaptador_dua"]}


def checar_plano(rasc: dict, habilidades: list[dict], it: Intencao) -> list[str]:
    """Checklist determinístico do revisor (anti-alucinação de código BNCC)."""
    base = bncc_por_codigo()
    probs = []
    recuperados = {h["codigo"] for h in habilidades}
    for c in rasc.get("habilidades", []):
        if c not in base:
            probs.append(f"código {c} NÃO existe na BNCC (alucinação)")
        elif recuperados and c not in recuperados:
            probs.append(f"código {c} não foi recuperado pelo buscador")
    if len(rasc.get("exercicios", [])) < 3:
        probs.append("menos de 3 exercícios")
    for e in rasc.get("exercicios", []):
        if e.get("habilidade") not in rasc.get("habilidades", []):
            probs.append(f"exercício ligado a código fora do plano ({e.get('habilidade')})")
        if e.get("nivel") not in {"fácil", "médio", "desafio"}:
            probs.append(f"exercício {e.get('numero')} com nível inválido ({e.get('nivel')})")
        if e.get("tipo") == "múltipla escolha" and len(e.get("alternativas") or []) != 4:
            probs.append(f"exercício {e.get('numero')} de múltipla escolha sem 4 alternativas")
        if not e.get("gabarito"):
            probs.append(f"exercício {e.get('numero')} sem gabarito")
        if it.necessidades and not e.get("versao_dua"):
            probs.append(f"exercício {e.get('numero')} sem versão adaptada (DUA)")
    if it.necessidades and not rasc.get("adaptacoes_dua"):
        probs.append("faltam adaptações DUA pedidas pelo professor")
    return probs


def revisor(state: CopilotoState) -> dict:
    probs = checar_plano(state.get("rascunho") or {}, state.get("habilidades") or [], _intencao(state))
    return {"criticas": probs, "ciclos_reflexao": state.get("ciclos_reflexao", 0) + (1 if probs else 0),
            "trajetoria": ["copiloto.revisor"]}


def apos_revisor(state: CopilotoState) -> str:
    ultimas = checar_plano(state.get("rascunho") or {}, state.get("habilidades") or [], _intencao(state))
    return "gerador" if ultimas and state.get("ciclos_reflexao", 0) <= 2 else "replanejar"


def apos_gerador(state: CopilotoState) -> str:
    """Se o gerador foi chamado de volta pelo revisor (ciclo Reflexion), retorna direto ao revisor."""
    passos, i = state.get("passos", []), state.get("passo_atual", 0)
    return "revisor" if i < len(passos) and passos[i] == "revisar" else "replanejar"


def finalizar(state: CopilotoState) -> dict:
    plano = state.get("rascunho") or {"habilidades": [h["codigo"] for h in state.get("habilidades") or []],
                                      "consulta": [f"{h['codigo']}: {h['texto']}" for h in state.get("habilidades") or []]}
    plano = {**plano, "pendencias_revisor": checar_plano(plano, state.get("habilidades") or [], _intencao(state))
             if state.get("rascunho") else []}
    return {"plano": plano, "trajetoria": ["copiloto.finalizar"]}


def construir_copiloto():
    g = StateGraph(CopilotoState)
    g.add_node("planejador", planejador)
    g.add_node("buscador_agente", buscador_agente)
    g.add_node("ferramentas", ToolNode(TOOLS, messages_key="msgs_react"))
    g.add_node("coletar_habilidades", coletar_habilidades)
    g.add_node("gerador", gerador)
    g.add_node("adaptador_dua", adaptador_dua)
    g.add_node("revisor", revisor)
    g.add_node("replanejar", replanejar)
    g.add_node("finalizar", finalizar)
    g.add_edge(START, "planejador")
    destinos = {v: v for v in ROTAS.values()} | {"finalizar": "finalizar"}
    g.add_conditional_edges("planejador", despachar, destinos)
    g.add_conditional_edges("replanejar", despachar, destinos)
    g.add_conditional_edges("buscador_agente", lambda s: tools_condition(s, messages_key="msgs_react"),
                            {"tools": "ferramentas", END: "coletar_habilidades"})
    g.add_edge("ferramentas", "buscador_agente")
    g.add_edge("coletar_habilidades", "replanejar")
    g.add_conditional_edges("gerador", apos_gerador, {"revisor": "revisor", "replanejar": "replanejar"})
    g.add_edge("adaptador_dua", "replanejar")
    g.add_conditional_edges("revisor", apos_revisor, {"gerador": "gerador", "replanejar": "replanejar"})
    g.add_edge("finalizar", END)
    return g.compile()


# ------------------------------------------------------------------ baseline ReAct puro (R6)
class S(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]


def plano_react_puro(pedido: str, intencao: dict | None = None, max_voltas: int = 6) -> dict:
    """Um único agente ReAct (agente ⇄ ToolNode) que busca e escreve o plano sozinho, sem planner nem revisor."""
    it = Intencao(**intencao) if intencao else Intencao(acao="planejar", recurso="plano_de_aula")
    sistema = SystemMessage(content=PROMPT_BUSCADOR.replace("Quando tiver de 2 a 4 habilidades pertinentes, responda "
                                                            "listando apenas os códigos escolhidos e por quê, sem chamar tools.",
                                                            "Depois, escreva o plano de aula completo (habilidades, objetivos, "
                                                            "etapas, 3 exercícios e adaptações se pedidas)."))

    def agente(s: S):
        llm = obter_llm()
        if llm is None:
            if not any(isinstance(m, ToolMessage) for m in s["messages"]):
                return {"messages": [AIMessage(content="", tool_calls=[{"name": "buscar_habilidade_bncc",
                        "args": {"consulta": pedido, "ano": it.ano, "componente": it.componente}, "id": "c1"}])]}
            return {"messages": [AIMessage(content="Plano gerado (dummy).")]}
        return {"messages": [llm.bind_tools(TOOLS).invoke([sistema, *s["messages"]])]}

    g = StateGraph(S)
    g.add_node("agente", agente)
    g.add_node("tools", ToolNode(TOOLS))
    g.add_edge(START, "agente")
    g.add_conditional_edges("agente", tools_condition)
    g.add_edge("tools", "agente")
    out = g.compile().invoke({"messages": [HumanMessage(content=pedido)]}, {"recursion_limit": 2 * max_voltas + 1})
    habs = []
    for m in out["messages"]:
        if isinstance(m, ToolMessage):
            try:
                d = json.loads(m.content)
                habs += [h for h in (d if isinstance(d, list) else [d]) if isinstance(h, dict) and "codigo" in h]
            except Exception:
                pass
    final = out["messages"][-1]
    # extrai o plano estruturado do texto final (mesmo schema, para comparar de igual para igual)
    from .llm import texto as _t
    plano = estruturado(PlanoDeAula, [SystemMessage(content="Converta o plano abaixo no schema, sem inventar nada."),
                                      HumanMessage(content=_t(final))],
                        lambda: _plano_dummy({"pedido": pedido, "habilidades": habs}, it))
    return {"plano": plano.model_dump(), "habilidades": habs,
            "chamadas_llm": sum(isinstance(m, AIMessage) for m in out["messages"]) + 1}
