"""Subgrafo PEDRO ESCOLAR — assistente de compras escolares (porte do agente Pedro do bloco anterior).

O Pedro (repo efraxpc/pedro_asistente_de_compras, LangChain AgentExecutor + funções) já raciocinava em passos
fixos: interpretar o pedido → validar contra o texto → localizar o item no catálogo (ReAct com tools) →
conferir o CEP → comparar ofertas EM CÓDIGO (centavos exatos) → recuperar políticas (RAG) → verificar →
redigir conselho verificado → renderizar. Aqui cada passo virou um NÓ explícito do StateGraph (tabela de
mapeamento em docs/RELATORIO.md §1.1). Os números são sempre calculados em código; o LLM só interpreta o
pedido, escolhe as buscas (ReAct) e explica o resultado — e a explicação só é publicada se todos os números
dela saírem dos fatos calculados (regra de src/pedro/precos.py::verificar_conselho).

    interpretar ─► validar_pedido ─┬─► esclarecer ─────────────────────────────────────────────┐
                                   └─► buscador_agente ⇄ ferramentas (ToolNode, tools_condition)│
                                          └─► coletar_itens ─┬─► esclarecer                     │
                                                             └─► consultar_cep ─► comparar_ofertas
          ─► validar_bncc ─► consultar_politicas (RAG) ─► verificar ─► explicar ─┬─► aprovacao_coordenacao (interrupt) ─┐
                                                                 └──────────────────────────────────────┴─► finalizar ─► END

Domínio: o mesmo do Pedro, COMPRAS ASSISTIDAS, agora guiadas pela BNCC: o Copiloto planeja a aula pela BNCC, o
handoff leva os códigos das habilidades e o `validar_bncc` sinaliza itens sem vínculo (política ESC-BNCC-01).
Compras ESCOLARES (materiais didáticos, kits STEM/robótica, livros paradidáticos, equipamentos de
sala) sobre um catálogo FICTÍCIO (data/catalogo_escolar.json) e políticas fictícias (data/politicas_compras_escolares).
"""
from __future__ import annotations

import json
import math
import os
import re
import uuid
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from .dados import normalizar, tokens
from .estado import PedroEscolarState
from .llm import estruturado, gerar_texto, modo_llm, obter_llm

RAIZ = Path(__file__).resolve().parent.parent
CATALOGO = RAIZ / "data" / "catalogo_escolar.json"
POLITICAS = RAIZ / "data" / "politicas_compras_escolares"
LIMITE_APROVACAO_CENTAVOS = 200_000      # ESC-ORC-01 §Aprovação da coordenação (R$ 2.000,00)
PRAZO_MATERIAIS_AULA = 21                # ESC-ORC-01 §Prazo para materiais de aula
ALUNOS_PADRAO = 30
COD_BNCC = re.compile(r"\bEF\d{2}[A-Z]{2}\d{2}\b")
Motivo = Literal["estoque", "pedido_minimo", "prazo", "orcamento", "entrega"]


# =========================================================== contratos (porte de src/pedro/contracts.py)
class Oferta(BaseModel):
    id: str
    item_id: str
    loja_id: str
    loja_nome: str
    preco_unitario_centavos: int = Field(ge=0)
    frete_centavos: int = Field(ge=0)
    estoque: int = Field(ge=0)
    prazo_dias: int = Field(ge=0)
    pedido_minimo: int = Field(default=1, ge=1)
    nacional: bool = True
    entrega_ufs: list[str] = Field(default_factory=lambda: ["*"])
    meses_historico: int = 0
    preco_anterior_centavos: Optional[int] = None
    preco_medio_centavos: Optional[int] = None


class SolicitacaoItem(BaseModel):
    """Um item do pedido. Ausências são None, nunca zero implícito (regra do Pedro)."""
    item_id: Optional[str] = None
    descricao: str = ""
    quantidade: Optional[int] = Field(default=None, gt=0)
    orcamento_centavos: Optional[int] = Field(default=None, ge=0)
    prazo_max_dias: Optional[int] = Field(default=None, ge=0)
    uf: Optional[str] = None
    origem_preferida: Optional[Literal["nacional", "internacional"]] = None

    def faltantes(self) -> list[str]:
        f = []
        if not (self.item_id or self.descricao.strip()):
            f.append("item")
        if self.quantidade is None:
            f.append("quantidade")
        return f


class Alternativa(BaseModel):
    oferta: Oferta
    total_centavos: int
    atende: bool
    motivos: list[Motivo] = Field(default_factory=list)


# Saída estruturada pedida ao LLM no nó `interpretar` (porte de contracts.Extracao + dialogue.interpretar_turno)
class ItemPedido(BaseModel):
    descricao: str = Field(description="Item como o professor escreveu (ex.: 'kits de robótica').")
    quantidade: Optional[int] = Field(default=None, description="Quantidade citada; null se não citada.")


class PedidoCompraLLM(BaseModel):
    itens: list[ItemPedido] = Field(description="Um elemento por item pedido.")
    orcamento_reais: Optional[float] = Field(default=None, description="Orçamento total em reais, se citado.")
    prazo_max_dias: Optional[int] = Field(default=None, description="Prazo máximo de entrega em dias, se citado.")
    cep: Optional[str] = Field(default=None, description="CEP da escola (8 dígitos), se citado.")
    preferencia_origem: Optional[Literal["nacional", "internacional"]] = Field(
        default=None, description="Só se o professor pedir EXPLICITAMENTE preferência por lojas nacionais/internacionais.")


# =========================================================== catálogo (porte de src/pedro/catalog.py)
@lru_cache
def catalogo() -> dict:
    return json.loads(CATALOGO.read_text(encoding="utf-8"))


def itens_por_id() -> dict[str, dict]:
    return {i["id"]: i for i in catalogo()["itens"]}


def ofertas(item_id: str) -> list[Oferta]:
    lojas = {l["id"]: l for l in catalogo()["lojas"]}
    out = []
    for o in catalogo()["ofertas"]:
        if o["item_id"] == item_id:
            l = lojas[o["loja_id"]]
            out.append(Oferta(**o, loja_nome=l["nome"], nacional=l["nacional"], entrega_ufs=l["entrega_ufs"]))
    return out


def _radicais(texto: str) -> set[str]:
    return {t[:5] for t in tokens(texto)}


def vinculo_bncc(item: dict, habilidades: list[str] | set[str] | None) -> list[str]:
    """Códigos BNCC do item (catálogo) que também estão no plano — base da política ESC-BNCC-01."""
    hab = set(habilidades or [])
    return [h for h in item.get("habilidades_bncc", []) if h in hab]


def buscar_itens(consulta: str, limite: int = 3, habilidades: list[str] | None = None) -> list[dict]:
    """Busca por ID ou por sobreposição de radicais (nome + tags), determinística (catalog.buscar do Pedro).
    Com `habilidades` (códigos BNCC do plano), itens vinculados a elas vêm primeiro (ESC-BNCC-01)."""
    ids = re.findall(r"ESC-[A-Z]{3}-\d{2}", consulta.upper())
    if ids:
        return [itens_por_id()[i] for i in ids if i in itens_por_id()]
    q = _radicais(consulta)
    pont = []
    for it in catalogo()["itens"]:
        r = _radicais(it["nome"] + " " + " ".join(it["tags"]))
        s = len(q & r)
        if s:
            pont.append((s, bool(vinculo_bncc(it, habilidades)), it))
    pont.sort(key=lambda x: (not x[1], -x[0], x[2]["id"]))
    return [it for _, _, it in pont[:limite]]


# =========================================================== regra de negócio (porte de src/pedro/business.py)
def brl(centavos: int) -> str:
    return f"R$ {centavos // 100:,}".replace(",", ".") + f",{centavos % 100:02d}"


ROTULOS = {"estoque": "estoque insuficiente", "pedido_minimo": "pedido mínimo", "prazo": "prazo",
           "orcamento": "orçamento", "entrega": "não entrega na UF da escola"}


def descrever_motivos(a: Alternativa) -> str:
    return ", ".join(f"pedido mínimo ({a.oferta.pedido_minimo} un.)" if m == "pedido_minimo" else ROTULOS[m]
                     for m in a.motivos)


def comparar(s: SolicitacaoItem, ofs: list[Oferta]) -> list[Alternativa]:
    """Igual ao `comparar` do Pedro: total = qtd × preço + UM frete; motivos exatos; ordena por
    (não atende, fora da preferência, total, prazo, loja). Acrescenta o motivo 'entrega' (UF do CEP)."""
    if s.faltantes():
        raise ValueError("faltam: " + ", ".join(s.faltantes()))
    res = []
    for o in ofs:
        total = s.quantidade * o.preco_unitario_centavos + o.frete_centavos
        motivos: list[Motivo] = []
        if o.estoque < s.quantidade:
            motivos.append("estoque")
        if s.quantidade < o.pedido_minimo:
            motivos.append("pedido_minimo")
        if s.prazo_max_dias is not None and o.prazo_dias > s.prazo_max_dias:
            motivos.append("prazo")
        if s.orcamento_centavos is not None and total > s.orcamento_centavos:
            motivos.append("orcamento")
        if s.uf and "*" not in o.entrega_ufs and s.uf not in o.entrega_ufs:
            motivos.append("entrega")
        res.append(Alternativa(oferta=o, total_centavos=total, atende=not motivos, motivos=motivos))
    pref = s.origem_preferida

    def fora(a: Alternativa) -> bool:
        return pref is not None and a.oferta.nacional != (pref == "nacional")

    return sorted(res, key=lambda a: (not a.atende, fora(a), a.total_centavos, a.oferta.prazo_dias, a.oferta.loja_id))


def variacao_percentual(atual: int, ref: int) -> int:
    return round(Fraction(100 * (atual - ref), ref))


def sinal_preco(o: Oferta) -> Optional[str]:
    """precos.sinal_preco do Pedro: situa o preço de hoje na média histórica (limiar fixo 5 p.p.)."""
    if not o.preco_medio_centavos:
        return None
    p = variacao_percentual(o.preco_unitario_centavos, o.preco_medio_centavos)
    nivel = "acima" if p >= 5 else "abaixo" if p <= -5 else "em linha com"
    return f"{o.loja_nome}: preço unitário {brl(o.preco_unitario_centavos)} está {nivel} a média de " \
           f"{o.meses_historico} meses ({brl(o.preco_medio_centavos)}, {p:+d}%)."


# =========================================================== ViaCEP (porte de src/pedro/integrations.py)
def consultar_cep_api(cep: str, simulado: bool | None = None) -> dict:
    cep = re.sub(r"\D", "", cep or "")
    if not re.fullmatch(r"\d{8}", cep):
        return {"estado": "invalido", "erro": "CEP deve ter oito dígitos"}
    if simulado is None:
        simulado = modo_llm() == "dummy" or os.getenv("AULA_VIVA_CEP_SIMULADO") == "1"
    if simulado:
        uf = "SP" if cep[0] in "01" else "RJ" if cep[:1] == "2" else "MG" if cep[:1] == "3" else "BA"
        return {"estado": "ok", "cep": cep, "cidade": "Cidade Simulada", "uf": uf, "modo": "simulado"}
    try:
        import httpx
        r = httpx.get(f"https://viacep.com.br/ws/{cep}/json/", timeout=5.0)
        r.raise_for_status()
        d = r.json()
        if d.get("erro"):
            return {"estado": "nao_encontrado", "cep": cep}
        return {"estado": "ok", "cep": cep, "cidade": d["localidade"], "uf": d["uf"], "modo": "real",
                "fonte": f"ViaCEP:{cep}"}
    except Exception as e:  # rede fora → segue sem filtro de UF, avisando
        return {"estado": "indisponivel", "erro": type(e).__name__}


# =========================================================== RAG de políticas (porte de src/pedro/rag.py)
@lru_cache
def trechos_politicas() -> list[dict]:
    out = []
    for arq in sorted(POLITICAS.glob("*.md")):
        txt = arq.read_text(encoding="utf-8")
        ident = re.search(r"\*\*Identificador:\*\*\s*([\w-]+)", txt)
        ident = ident.group(1) if ident else arq.stem
        for bloco in re.split(r"\n## ", txt)[1:]:
            secao, _, corpo = bloco.partition("\n")
            out.append({"fonte_id": f"{ident}#{normalizar(secao).replace(' ', '-')}", "fonte": arq.name,
                        "secao": secao.strip(), "texto": corpo.strip()})
    return out


class PoliticasLocal:
    backend = "local-tfidf"

    def __init__(self):
        self.docs = trechos_politicas()
        self.tf = [_contar(d["secao"] + " " + d["texto"]) for d in self.docs]
        df: dict[str, int] = {}
        for tf in self.tf:
            for t in tf:
                df[t] = df.get(t, 0) + 1
        n = len(self.docs)
        self.idf = {t: math.log((n + 1) / (c + 1)) + 1 for t, c in df.items()}

    def buscar(self, consulta: str, k: int = 3) -> list[dict]:
        q = _contar(consulta)
        res = []
        for d, tf in zip(self.docs, self.tf):
            s = sum(q[t] * tf.get(t, 0) * self.idf.get(t, 0) ** 2 for t in q)
            norma = math.sqrt(sum((v * self.idf[t]) ** 2 for t, v in tf.items())) or 1
            if s:
                res.append((s / norma, d))
        res.sort(key=lambda x: (-x[0], x[1]["fonte_id"]))
        return [{**d, "score": round(s, 3)} for s, d in res[:k]]


def _contar(texto: str) -> dict[str, int]:
    c: dict[str, int] = {}
    for t in _radicais_lista(texto):
        c[t] = c.get(t, 0) + 1
    return c


def _radicais_lista(texto: str) -> list[str]:
    return [t[:6] for t in tokens(texto)]


class PoliticasSupabase:
    """Mesma interface, tabela `politicas_compras_escolares` (infra/supabase_pgvector.sql)."""
    backend = "supabase-pgvector"

    def __init__(self, dsn: str):
        import psycopg
        from langchain_google_genai import GoogleGenerativeAIEmbeddings
        from aula_viva import llm as _llm  # noqa: F401  garante .env carregado e GOOGLE_API_KEY definido antes dos embeddings
        self.dsn = dsn
        self.emb = GoogleGenerativeAIEmbeddings(model="models/gemini-embedding-001", output_dimensionality=768)
        with psycopg.connect(dsn) as con:   # tabela precisa existir e cobrir TODAS as seções locais; senão cai no local
            ids = {r[0] for r in con.execute("select fonte_id from politicas_compras_escolares").fetchall()}
        faltam = {t["fonte_id"] for t in trechos_politicas()} - ids
        if not ids or faltam:   # índice desatualizado (ex.: política nova ainda não reindexada) → local
            raise RuntimeError(f"índice de políticas desatualizado ({len(faltam)} seção(ões) sem embedding)")

    def buscar(self, consulta: str, k: int = 3) -> list[dict]:
        try:
            return self._buscar_pg(consulta, k)
        except Exception as e:  # embeddings/cota/rede fora em tempo de execução → índice local nesta consulta
            print(f"[rag-politicas] Supabase falhou na consulta ({type(e).__name__}); usando índice local.")
            return [{**t, "backend": "local-tfidf (fallback)"} for t in PoliticasLocal().buscar(consulta, k)]

    def _buscar_pg(self, consulta: str, k: int) -> list[dict]:
        import psycopg
        v = self.emb.embed_query(consulta)
        with psycopg.connect(self.dsn) as con:
            rows = con.execute("select fonte_id, fonte, secao, texto, 1 - (embedding <=> %(v)s::vector) from "
                               "politicas_compras_escolares order by embedding <=> %(v)s::vector limit %(k)s",
                               {"v": str(v), "k": k}).fetchall()
        return [dict(zip(["fonte_id", "fonte", "secao", "texto", "score"], r)) for r in rows]


@lru_cache
def obter_politicas():
    dsn = os.getenv("SUPABASE_DB_URL")
    if dsn:
        try:
            return PoliticasSupabase(dsn)
        except Exception as e:
            print(f"[rag-politicas] Supabase indisponível ({type(e).__name__}); usando índice local.")
    return PoliticasLocal()


# =========================================================== tools do ReAct (porte de agent.ferramentas)
@tool
def buscar_itens_catalogo(consulta: str, habilidades: Optional[list[str]] = None) -> str:
    """Busca itens no catálogo escolar FICTÍCIO por nome, uso ou ID (ex.: 'kit de robótica', 'projetor',
    'ESC-EQP-07'). `habilidades`: códigos BNCC do plano (ex.: ['EF06MA07']); itens vinculados a eles vêm primeiro.
    Devolve JSON com id, nome, categoria, uso (por aluno, por grupo de 4, por turma) e habilidades_bncc."""
    return json.dumps([{k: i.get(k) for k in ("id", "nome", "categoria", "uso", "habilidades_bncc")}
                       for i in buscar_itens(consulta, habilidades=habilidades)], ensure_ascii=False)


@tool
def ver_ofertas(item_id: str) -> str:
    """Lista as ofertas (lojas fictícias) de um item do catálogo: preço unitário, frete, estoque e prazo.
    Só para consulta: a comparação e o total são calculados pelo sistema, não pelo modelo."""
    return json.dumps([{"oferta": o.id, "loja": o.loja_nome, "preco": brl(o.preco_unitario_centavos),
                        "frete": brl(o.frete_centavos), "estoque": o.estoque, "prazo_dias": o.prazo_dias}
                       for o in ofertas(item_id.strip().upper())], ensure_ascii=False)


TOOLS = [buscar_itens_catalogo, ver_ofertas]

PROMPT_BUSCADOR = (
    "Você é o buscador do Pedro Escolar (compras escolares, catálogo fictício). Para CADA item do pedido, chame "
    "buscar_itens_catalogo com a descrição do item (pode chamar várias vezes em paralelo); se o pedido trouxer "
    "habilidades BNCC do plano, passe-as no argumento `habilidades`. Use ver_ofertas só se "
    "precisar confirmar que o item tem ofertas. Nunca invente IDs nem preços. Quando todos os itens tiverem um ID, "
    "responda em uma linha por item: 'descrição → ID', sem chamar ferramentas."
)


# =========================================================== nós
def _num_no_texto(valor, texto: str) -> bool:
    """planner.validar_plano do Pedro: um dado extraído pelo LLM só vale se aparece no texto original."""
    if valor is None:
        return True
    if valor == 1 and re.search(r"(?i)\b(um|uma)\b", texto):
        return True
    digitos = re.sub(r"\D", "", texto)
    v = str(int(valor)) if isinstance(valor, (int, float)) and float(valor).is_integer() else str(valor)
    return re.sub(r"\D", "", v) in digitos


_NUM_ITEM = re.compile(r"(\d+)\s+((?:kits?|unidades?|caixas?|cadernos?|projetor(?:es)?|chromebooks?|microsc[oó]pios?|"
                       r"livros?|exemplares|jogos?|conjuntos?|notebooks?|materia(?:l|is))\b[^,;.]*?)(?=,|;|\.|\se\s\d|"
                       r"\spara\s|\scom\s|\sorçamento|\sorcamento|\sprazo|\sentrega|\sno\s|$)", re.I)


def _interpretar_dummy(pedido: str) -> PedidoCompraLLM:
    itens = [ItemPedido(descricao=m.group(2).strip(), quantidade=int(m.group(1))) for m in _NUM_ITEM.finditer(pedido)]
    if not itens:
        um = re.search(r"(?i)\b(?:um|uma)\s+(\w+)", pedido)
        alvo = re.sub(r"(?i)\b(preciso|quero|comprar|cotar|cote|cotação|de|um|uma|para|a|o|sala)\b", " ", pedido)
        itens = [ItemPedido(descricao=re.sub(r"\s+", " ", alvo).strip()[:80], quantidade=1 if um else None)]
    orc = re.search(r"(?i)or[cç]amento[^\d]{0,20}([\d.]+(?:,\d{2})?)", pedido)
    prazo = re.search(r"(?i)(?:prazo|em at[eé]|chegar em)[^\d]{0,15}(\d+)\s*dias", pedido)
    cep = re.search(r"\b(\d{5})-?(\d{3})\b", pedido)
    pref = None
    if re.search(r"(?i)\b(prefiro|preferência|prefer[eê]ncia)\b.*\bnaciona", pedido):
        pref = "nacional"
    return PedidoCompraLLM(itens=itens,
                           orcamento_reais=float(orc.group(1).replace(".", "").replace(",", ".")) if orc else None,
                           prazo_max_dias=int(prazo.group(1)) if prazo else None,
                           cep=cep.group(1) + cep.group(2) if cep else None, preferencia_origem=pref)


PROMPT_INTERPRETAR = (
    "Você é o intérprete do Pedro Escolar, assistente de compras ESCOLARES. Extraia do pedido do professor: "
    "os itens (descrição como escrita + quantidade citada; o artigo 'um'/'uma' antes do item significa quantidade 1), orçamento total em reais, prazo máximo em dias, CEP "
    "da escola e preferência de origem das lojas SOMENTE se pedida explicitamente. Não invente nada: o que não "
    "estiver no texto fica null."
)


def interpretar(state: PedroEscolarState) -> dict:
    """Passo 1 do Pedro (dialogue.interpretar_turno): LLM extrai a solicitação estruturada.
    Se veio um handoff do Copiloto (`pedido_compra`), ele já é estruturado e o LLM não é chamado."""
    h = state.get("pedido_compra") or {}
    if h.get("itens"):
        sol = {"itens": [dict(i) for i in h["itens"]], "orcamento_centavos": h.get("orcamento_centavos"),
               "prazo_max_dias": h.get("prazo_max_dias"), "cep": h.get("cep"), "origem": "copiloto",
               "preferencia_origem": None, "habilidades_plano": list(h.get("habilidades_plano") or [])}
        return {"solicitacao": sol, "trajetoria": ["pedro_escolar.interpretar"]}
    pedido = state.get("pedido", "")
    p = estruturado(PedidoCompraLLM, [SystemMessage(content=PROMPT_INTERPRETAR), HumanMessage(content=pedido)],
                    lambda: _interpretar_dummy(pedido), rapido=True)
    sol = {"itens": [{"descricao": i.descricao, "quantidade": i.quantidade} for i in p.itens],
           "orcamento_centavos": round(p.orcamento_reais * 100) if p.orcamento_reais else None,
           "prazo_max_dias": p.prazo_max_dias, "cep": re.sub(r"\D", "", p.cep) if p.cep else None,
           "preferencia_origem": p.preferencia_origem, "origem": "professor",
           "_orcamento_reais": p.orcamento_reais,
           # códigos BNCC citados pelo professor no próprio pedido (ESC-BNCC-01); nunca inventados pelo LLM
           "habilidades_plano": list(dict.fromkeys(COD_BNCC.findall(pedido.upper())))}
    return {"solicitacao": sol, "trajetoria": ["pedro_escolar.interpretar"]}


def validar_pedido(state: PedroEscolarState) -> dict:
    """Passo 2 do Pedro (planner.validar_plano + contracts.Solicitacao.faltantes + memory.salvar_preferencia):
    descarta números que o LLM 'viu' mas não estão no texto; lista o que falta; grava preferência só se explícita."""
    sol = dict(state.get("solicitacao") or {})
    pedido = state.get("pedido", "")
    avisos = []
    if sol.get("origem") == "professor":
        for it in sol["itens"]:
            if not _num_no_texto(it.get("quantidade"), pedido):
                avisos.append(f"quantidade {it['quantidade']} não aparece no pedido (descartada)")
                it["quantidade"] = None
        reais = sol.pop("_orcamento_reais", None)
        if reais is not None and not _num_no_texto(int(reais), pedido.replace(".", "")):
            avisos.append("orçamento não aparece no pedido (descartado)")
            sol["orcamento_centavos"] = None
        for campo in ("prazo_max_dias", "cep"):
            if not _num_no_texto(sol.get(campo), pedido):
                avisos.append(f"{campo} não aparece no pedido (descartado)")
                sol[campo] = None
    for it in sol.get("itens", []):   # "um projetor" = 1 (o LLM às vezes devolve null; achado da avaliação real)
        if it.get("quantidade") is None and it.get("descricao") and re.search(
                r"(?i)\b(um|uma)\s+" + re.escape(it["descricao"].split()[0]), pedido):
            it["quantidade"] = 1
    faltam = []
    for it in sol.get("itens", []):
        s = SolicitacaoItem(item_id=it.get("item_id"), descricao=it.get("descricao", ""), quantidade=it.get("quantidade"))
        faltam += [f"{f} de '{it.get('descricao') or it.get('item_id')}'" for f in s.faltantes()]
    if not sol.get("itens"):
        faltam.append("item")
    upd: dict = {"solicitacao": {**sol, "avisos": avisos}, "faltantes": faltam, "trajetoria": ["pedro_escolar.validar_pedido"]}
    pref = sol.get("preferencia_origem")
    explicita = bool(re.search(r"(?i)\b(prefiro|prefer[eê]ncia|guarde|lembre)\b", pedido))
    if pref and explicita:   # memória compartilhada de longo prazo (só com pedido explícito)
        upd["preferencias_compra"] = {**(state.get("preferencias_compra") or {}), "origem_lojas": pref}
    return upd


def apos_validar(state: PedroEscolarState) -> str:
    return "esclarecer" if state.get("faltantes") else "buscador_agente"


def esclarecer(state: PedroEscolarState) -> dict:
    """agent.renderizar(estado='esclarecimento') do Pedro: pergunta o que falta, sem comparar nada."""
    falt = state.get("faltantes") or ["item"]
    compra = {"status": "esclarecimento", "faltantes": falt,
              "mensagem": "Para cotar preciso de: " + "; ".join(falt) + ". Ex.: 'Cotar 8 kits de robótica, "
                          "orçamento de R$ 3.000, prazo de 15 dias, CEP 01310-100'."}
    return {"compra": compra, "trajetoria": ["pedro_escolar.esclarecer"]}


def buscador_agente(state: PedroEscolarState) -> dict:
    """Passo 3 do Pedro (tools buscar_produtos/consultar_catalogo do AgentExecutor) como ReAct explícito."""
    sol = state.get("solicitacao") or {}
    pendentes = [i for i in sol.get("itens", []) if not i.get("item_id")]
    msgs = state.get("msgs_react") or []
    novo: list = []
    if not msgs:
        lista = "\n".join(f"- {i.get('quantidade')} × {i['descricao']}" for i in pendentes) or "(todos com ID)"
        habs = sol.get("habilidades_plano") or []
        novo.append(HumanMessage(content=f"Itens a localizar no catálogo:\n{lista}"
                                 + (f"\nHabilidades BNCC do plano: {', '.join(habs)}" if habs else "")))
        msgs = novo
    llm = obter_llm(rapido=True)
    if not pendentes:
        resp = AIMessage(content="Todos os itens já vieram com ID do catálogo.")
    elif llm is None:  # dummy: 1ª volta chama a tool para cada item; 2ª encerra
        if not any(isinstance(m, ToolMessage) for m in msgs):
            args = lambda i: {"consulta": i["descricao"], **({"habilidades": sol["habilidades_plano"]}
                                                              if sol.get("habilidades_plano") else {})}
            resp = AIMessage(content="", tool_calls=[{"name": "buscar_itens_catalogo", "args": args(i),
                                                      "id": f"call_{uuid.uuid4().hex[:8]}"} for i in pendentes])
        else:
            resp = AIMessage(content="Itens localizados no catálogo.")
    else:
        resp = llm.bind_tools(TOOLS).invoke([SystemMessage(content=PROMPT_BUSCADOR), *msgs])
    return {"msgs_react": novo + [resp], "trajetoria": ["pedro_escolar.buscador_agente"]}


def coletar_itens(state: PedroEscolarState) -> dict:
    """verification.ancorar_catalogo do Pedro: só vale ID que saiu de uma ToolMessage (ou do handoff);
    para cada item escolhe, em código, o candidato com maior sobreposição com a descrição."""
    sol = state.get("solicitacao") or {}
    base = itens_por_id()
    candidatos: dict[str, dict] = {}
    for m in state.get("msgs_react") or []:
        if isinstance(m, ToolMessage):
            try:
                dados = json.loads(m.content if isinstance(m.content, str) else str(m.content))
            except json.JSONDecodeError:
                continue
            for d in dados if isinstance(dados, list) else [dados]:
                if isinstance(d, dict) and d.get("id") in base:
                    candidatos[d["id"]] = base[d["id"]]
    resolvidos, falt = [], []
    habs = sol.get("habilidades_plano") or []
    for it in sol.get("itens", []):
        iid = it.get("item_id")
        if not iid:   # empate de sobreposição → prefere o item vinculado às habilidades BNCC do plano
            q = _radicais(it["descricao"])
            pont = sorted(((len(q & _radicais(c["nome"] + " " + " ".join(c["tags"]))), bool(vinculo_bncc(c, habs)), c["id"])
                           for c in candidatos.values()), key=lambda x: (-x[0], not x[1], x[2]))
            iid = pont[0][2] if pont and pont[0][0] > 0 else None
        if iid in base:
            resolvidos.append({**it, "item_id": iid, "nome": base[iid]["nome"], "categoria": base[iid]["categoria"],
                               "habilidades_bncc": vinculo_bncc(base[iid], habs)})
        else:
            falt.append(f"item do catálogo para '{it.get('descricao')}'")
    limpar = [RemoveMessage(id=m.id) for m in state.get("msgs_react") or [] if m.id]
    return {"itens_resolvidos": resolvidos, "faltantes": falt, "msgs_react": limpar,
            "trajetoria": ["pedro_escolar.coletar_itens"]}


def apos_coletar(state: PedroEscolarState) -> str:
    return "esclarecer" if state.get("faltantes") or not state.get("itens_resolvidos") else "consultar_cep"


def consultar_cep(state: PedroEscolarState) -> dict:
    """Tool consultar_cep do Pedro (integrations.py, ViaCEP) como nó: confirma cidade/UF da escola."""
    cep = (state.get("solicitacao") or {}).get("cep")
    info = consultar_cep_api(cep) if cep else {"estado": "nao_informado"}
    return {"cep_info": info, "trajetoria": ["pedro_escolar.consultar_cep"]}


def comparar_ofertas(state: PedroEscolarState) -> dict:
    """Tool comparar_ofertas do Pedro (business.comparar + verification.resposta_local) como nó determinístico.
    O orçamento informado vale por item quando há um só item; com vários, vale para o total (checado depois)."""
    sol = state.get("solicitacao") or {}
    itens = state.get("itens_resolvidos") or []
    uf = (state.get("cep_info") or {}).get("uf")
    pref = (state.get("preferencias_compra") or {}).get("origem_lojas")
    comps = []
    for it in itens:
        s = SolicitacaoItem(item_id=it["item_id"], descricao=it.get("descricao", ""), quantidade=it["quantidade"],
                            orcamento_centavos=sol.get("orcamento_centavos") if len(itens) == 1 else None,
                            prazo_max_dias=sol.get("prazo_max_dias"), uf=uf, origem_preferida=pref)
        alts = comparar(s, ofertas(it["item_id"]))
        validas = [a for a in alts if a.atende]
        venc = validas[0] if validas else None
        barata = min(validas, key=lambda a: (a.total_centavos, a.oferta.prazo_dias, a.oferta.loja_id)) if validas else None
        comps.append({"item_id": it["item_id"], "nome": it["nome"], "categoria": it["categoria"], "quantidade": it["quantidade"],
                      "solicitacao": s.model_dump(), "alternativas": [a.model_dump() for a in alts],
                      "vencedora": venc.model_dump() if venc else None,
                      "mais_barata_sem_preferencia": barata.model_dump() if barata and venc and
                      barata.total_centavos < venc.total_centavos else None})
    return {"comparacoes": comps, "trajetoria": ["pedro_escolar.comparar_ofertas"]}


def validar_bncc(state: PedroEscolarState) -> dict:
    """NOVO no grafo (política ESC-BNCC-01): confere EM CÓDIGO se cada item cotado está vinculado a uma habilidade
    BNCC do plano (catálogo `habilidades_bncc` ∩ códigos do plano). Não descarta oferta: gera alertas que vão
    para a aprovação da coordenação e para o resultado da compra."""
    sol = state.get("solicitacao") or {}
    plano = list(dict.fromkeys(sol.get("habilidades_plano") or []))
    base = itens_por_id()
    comps, alertas = [], []
    for c in state.get("comparacoes") or []:
        vinc = vinculo_bncc(base.get(c["item_id"], {}), plano)
        comps.append({**c, "habilidades_bncc": vinc, "vinculo_bncc": bool(vinc)})
        if plano and not vinc:
            alertas.append(f"{c['nome']} ({c['item_id']}) sem vínculo com as habilidades BNCC do plano "
                           f"({', '.join(plano)}) [ESC-BNCC-01]")
    if comps and not plano:
        alertas.append("Pedido sem plano de aula: vínculo BNCC não verificado [ESC-BNCC-01]")
    return {"comparacoes": comps, "alertas_bncc": alertas, "trajetoria": ["pedro_escolar.validar_bncc"]}


def consultar_politicas(state: PedroEscolarState) -> dict:
    """Tool consultar_politicas do Pedro (rag.consultar) como nó: consulta montada a partir das categorias."""
    comps = state.get("comparacoes") or []
    cats = {c["categoria"] for c in comps}
    consultas = ["aprovação da coordenação orçamento por turma total do pedido",
                 "vínculo da compra com habilidade BNCC do plano de aula"]
    if "equipamento_sala" in cats:
        consultas.append("chromebook contas gerenciadas dados de alunos LGPD entrega")
    if cats & {"livro_paradidatico"}:
        consultas.append("livro didático PNLD paradidático")
    if (state.get("solicitacao") or {}).get("origem") == "copiloto":
        consultas.append("prazo para materiais de aula plano de aula")
    store = obter_politicas()
    vistos, trechos = set(), []
    for q in consultas:
        for t in store.buscar(q, k=2):
            if t["fonte_id"] not in vistos:
                vistos.add(t["fonte_id"])
                trechos.append({k: t[k] for k in ("fonte_id", "secao", "texto")} | {"backend": t.get("backend", store.backend)})
    return {"politicas": trechos, "trajetoria": ["pedro_escolar.consultar_politicas"]}


def total_geral(comps: list[dict]) -> Optional[int]:
    if not comps or any(c["vencedora"] is None for c in comps):
        return None
    return sum(c["vencedora"]["total_centavos"] for c in comps)


def verificar_compra(comps: list[dict], sol: dict) -> list[str]:
    """verification.verificar do Pedro: recalcula tudo a partir do catálogo e rejeita qualquer divergência."""
    erros = []
    base = {o["id"]: o for o in catalogo()["ofertas"]}
    for c in comps:
        for a in c["alternativas"]:
            o = base.get(a["oferta"]["id"])
            if o is None:
                erros.append(f"oferta {a['oferta']['id']} não existe no catálogo")
                continue
            if a["total_centavos"] != c["quantidade"] * o["preco_unitario_centavos"] + o["frete_centavos"]:
                erros.append(f"total divergente em {o['id']}")
        cat = itens_por_id().get(c["item_id"], {}).get("habilidades_bncc", [])
        if any(h not in cat for h in c.get("habilidades_bncc", [])):   # código BNCC fora do catálogo = inventado
            erros.append(f"vínculo BNCC de {c['item_id']} não consta do catálogo")
        v = c["vencedora"]
        if v is None:
            continue
        if not v["atende"]:
            erros.append(f"vencedora {v['oferta']['id']} não atende às restrições")
        melhores = [a for a in c["alternativas"] if a["atende"]]
        if melhores and melhores[0]["oferta"]["id"] != v["oferta"]["id"]:
            erros.append(f"vencedora de {c['item_id']} não é a 1ª válida da ordenação")
    return erros


def verificar(state: PedroEscolarState) -> dict:
    erros = verificar_compra(state.get("comparacoes") or [], state.get("solicitacao") or {})
    return {"verificacao": erros, "trajetoria": ["pedro_escolar.verificar"]}


def fatos(state: PedroEscolarState) -> list[str]:
    """Fatos calculados em código — a ÚNICA fonte de números que o LLM pode citar."""
    comps = state.get("comparacoes") or []
    sol = state.get("solicitacao") or {}
    fs = []
    for c in comps:
        v = c["vencedora"]
        if v:
            fs.append(f"{c['quantidade']} × {c['nome']}: vence {v['oferta']['loja_nome']} com total {brl(v['total_centavos'])} "
                      f"(prazo {v['oferta']['prazo_dias']} dias; oferta {v['oferta']['id']}).")
        else:
            fs.append(f"{c['quantidade']} × {c['nome']}: nenhuma oferta atende às restrições.")
        for a in c["alternativas"]:
            if not a["atende"]:
                fs.append(f"{a['oferta']['loja_nome']} descartada ({descrever_motivos(Alternativa(**a))}), total {brl(a['total_centavos'])}.")
        if c.get("mais_barata_sem_preferencia"):
            b = c["mais_barata_sem_preferencia"]
            fs.append(f"Sem a preferência por lojas nacionais, a mais barata seria {b['oferta']['loja_nome']} por {brl(b['total_centavos'])}.")
        if v and (sp := sinal_preco(Oferta(**v["oferta"]))):
            fs.append(sp)
        if c.get("habilidades_bncc"):
            fs.append(f"{c['nome']} atende às habilidades BNCC do plano: {', '.join(c['habilidades_bncc'])} [ESC-BNCC-01].")
    fs += [f"Alerta: {a}." for a in state.get("alertas_bncc") or []]
    tg = total_geral(comps)
    if tg is not None:
        fs.append(f"Total geral do pedido: {brl(tg)}.")
        if sol.get("orcamento_centavos"):
            fs.append(f"Orçamento informado: {brl(sol['orcamento_centavos'])}.")
        fs.append(f"Limite sem aprovação da coordenação: {brl(LIMITE_APROVACAO_CENTAVOS)}.")
    return fs


def _numeros(texto: str) -> set[str]:
    """precos._numeros do Pedro: todos os números (com vírgula/ponto normalizados)."""
    return {n.replace(".", "") for n in re.findall(r"\d[\d.]*(?:,\d+)?", texto)}


def verificar_explicacao(texto: str, fs: list[str]) -> list[str]:
    permitidos = _numeros(" ".join(fs))
    return [f"número {n} não está nos fatos" for n in _numeros(texto) if n not in permitidos]


def explicar(state: PedroEscolarState) -> dict:
    """precos.aconselhar do Pedro: o LLM só INTERPRETA/EXPLICA os fatos; publica-se se os números conferem."""
    fs = fatos(state)
    pol = "\n".join(f"[{p['fonte_id']}] {p['texto'][:300]}" for p in state.get("politicas") or [])

    def _modelo():
        vencs = [f for f in fs if ": vence " in f or "nenhuma oferta atende" in f]
        tot = [f for f in fs if f.startswith("Total geral")]
        aprov = " Pedido acima do limite: precisa da aprovação da coordenação [ESC-ORC-01]." if precisa_aprovacao(state) else ""
        bncc = [f for f in fs if "habilidades BNCC do plano:" in f or f.startswith("Alerta:")]
        return " ".join(vencs + tot) + aprov + ("" if not bncc else " " + " ".join(bncc))
    if state.get("verificacao"):
        return {"explicacao": "Não publico recomendação: a verificação encontrou divergências.", "trajetoria": ["pedro_escolar.explicar"]}
    txt = gerar_texto([SystemMessage(content=(
        "Você é o Pedro Escolar. Em 2 a 4 frases em português do Brasil, explique ao professor qual loja venceu "
        "cada item e por que as outras foram descartadas, diga a habilidade BNCC que cada item atende (ou o alerta "
        "de falta de vínculo) e cite a política aplicável pelo identificador entre colchetes. Use SOMENTE números que aparecem nos FATOS (copie-os exatamente); não calcule nada novo.")),
        HumanMessage(content="FATOS:\n" + "\n".join(fs) + "\n\nPOLÍTICAS:\n" + pol)], _modelo, rapido=True).strip()
    erros = verificar_explicacao(txt, fs)
    fonte = "llm verificado"
    if erros:
        txt, fonte = _modelo(), f"modelo fixo (LLM rejeitado: {'; '.join(erros[:3])})"
    elif modo_llm() == "dummy":
        fonte = "modelo fixo (dummy)"
    return {"explicacao": txt, "trajetoria": ["pedro_escolar.explicar"],
            "decisao_coordenacao": {"fonte_explicacao": fonte}}


def precisa_aprovacao(state: PedroEscolarState) -> bool:
    tg = total_geral(state.get("comparacoes") or [])
    orc = (state.get("solicitacao") or {}).get("orcamento_centavos")
    return tg is not None and (tg > LIMITE_APROVACAO_CENTAVOS or (orc is not None and tg > orc))


def apos_explicar(state: PedroEscolarState) -> str:
    return "aprovacao_coordenacao" if precisa_aprovacao(state) and not state.get("verificacao") else "finalizar"


def aprovacao_coordenacao(state: PedroEscolarState) -> dict:
    """NOVO no grafo (não existia no Pedro): HITL da coordenação — interrupt → aprovar/rejeitar → resume."""
    comps = state.get("comparacoes") or []
    tg = total_geral(comps)
    orc = (state.get("solicitacao") or {}).get("orcamento_centavos")
    alertas = state.get("alertas_bncc") or []
    decisao = interrupt({
        "tipo": "aprovacao_compra",
        "mensagem": f"Pedido de {brl(tg)} acima do limite de {brl(LIMITE_APROVACAO_CENTAVOS)} (ESC-ORC-01): a coordenação "
                    "aprova ou rejeita?" + (f" Orçamento informado: {brl(orc)}." if orc else "")
                    + (f" Atenção: {len(alertas)} alerta(s) de vínculo BNCC (ESC-BNCC-01)." if alertas else ""),
        "total_centavos": tg, "limite_centavos": LIMITE_APROVACAO_CENTAVOS,
        "itens": [{"item": c["nome"], "quantidade": c["quantidade"], "loja": c["vencedora"]["oferta"]["loja_nome"],
                   "total": brl(c["vencedora"]["total_centavos"]), "habilidades_bncc": c.get("habilidades_bncc", [])}
                  for c in comps if c["vencedora"]],
        "habilidades_plano": (state.get("solicitacao") or {}).get("habilidades_plano") or [],
        "alertas_bncc": alertas,
    })
    if not isinstance(decisao, dict):
        decisao = {"acao": str(decisao)}
    return {"decisao_coordenacao": {**(state.get("decisao_coordenacao") or {}), **decisao},
            "trajetoria": ["pedro_escolar.aprovacao_coordenacao"]}


def finalizar(state: PedroEscolarState) -> dict:
    """agent.renderizar do Pedro: consolida o resultado público (só isto volta ao grafo pai)."""
    comps = state.get("comparacoes") or []
    tg = total_geral(comps)
    dec = state.get("decisao_coordenacao") or {}
    if state.get("verificacao"):
        status = "nao_verificada"
    elif tg is None:
        status = "sem_oferta"
    elif "acao" in dec:
        status = "aprovada_coordenacao" if dec["acao"] == "aprovar" else "rejeitada_coordenacao"
    else:
        status = "dentro_do_limite"
    compra = {
        "status": status, "total_centavos": tg, "total_brl": brl(tg) if tg is not None else None,
        "orcamento_centavos": (state.get("solicitacao") or {}).get("orcamento_centavos"),
        "limite_aprovacao_centavos": LIMITE_APROVACAO_CENTAVOS,
        "itens": [{"item_id": c["item_id"], "nome": c["nome"], "quantidade": c["quantidade"],
                   "habilidades_bncc": c.get("habilidades_bncc", []), "vinculo_bncc": c.get("vinculo_bncc", False),
                   "vencedora": ({"oferta_id": c["vencedora"]["oferta"]["id"], "loja": c["vencedora"]["oferta"]["loja_nome"],
                                  "total_centavos": c["vencedora"]["total_centavos"], "total_brl": brl(c["vencedora"]["total_centavos"]),
                                  "prazo_dias": c["vencedora"]["oferta"]["prazo_dias"]} if c["vencedora"] else None),
                   "alternativas": [{"oferta_id": a["oferta"]["id"], "loja": a["oferta"]["loja_nome"],
                                     "total_brl": brl(a["total_centavos"]), "atende": a["atende"],
                                     "motivos": a["motivos"],
                                     # valores já calculados em `comparar` (expostos para o gráfico da UI)
                                     "total_centavos": a["total_centavos"],
                                     "preco_unitario_centavos": a["oferta"].get("preco_unitario_centavos"),
                                     "frete_centavos": a["oferta"].get("frete_centavos"),
                                     "prazo_dias": a["oferta"].get("prazo_dias")} for a in c["alternativas"]]} for c in comps],
        "cep": state.get("cep_info") or {},
        "politicas": [{"fonte_id": p["fonte_id"], "secao": p["secao"], "backend": p.get("backend")} for p in state.get("politicas") or []],
        "explicacao": state.get("explicacao", ""),
        "fonte_explicacao": dec.get("fonte_explicacao"),
        "coordenacao": {k: v for k, v in dec.items() if k != "fonte_explicacao"},
        "origem_pedido": (state.get("solicitacao") or {}).get("origem"),
        "habilidades_plano": (state.get("solicitacao") or {}).get("habilidades_plano") or [],
        "alertas_bncc": state.get("alertas_bncc") or [],
        "avisos": (state.get("solicitacao") or {}).get("avisos", []),
        "aviso_ficticio": "Catálogo e políticas FICTÍCIOS (demonstração).",
    }
    return {"compra": compra, "trajetoria": ["pedro_escolar.finalizar"]}


def construir_pedro_escolar():
    g = StateGraph(PedroEscolarState)
    for nome, fn in [("interpretar", interpretar), ("validar_pedido", validar_pedido), ("esclarecer", esclarecer),
                     ("buscador_agente", buscador_agente), ("coletar_itens", coletar_itens),
                     ("consultar_cep", consultar_cep), ("comparar_ofertas", comparar_ofertas), ("validar_bncc", validar_bncc),
                     ("consultar_politicas", consultar_politicas), ("verificar", verificar), ("explicar", explicar),
                     ("aprovacao_coordenacao", aprovacao_coordenacao), ("finalizar", finalizar)]:
        g.add_node(nome, fn)
    g.add_node("ferramentas", ToolNode(TOOLS, messages_key="msgs_react"))
    g.add_edge(START, "interpretar")
    g.add_edge("interpretar", "validar_pedido")
    g.add_conditional_edges("validar_pedido", apos_validar, {"esclarecer": "esclarecer", "buscador_agente": "buscador_agente"})
    g.add_conditional_edges("buscador_agente", lambda s: tools_condition(s, messages_key="msgs_react"),
                            {"tools": "ferramentas", END: "coletar_itens"})
    g.add_edge("ferramentas", "buscador_agente")
    g.add_conditional_edges("coletar_itens", apos_coletar, {"esclarecer": "esclarecer", "consultar_cep": "consultar_cep"})
    g.add_edge("consultar_cep", "comparar_ofertas")
    g.add_edge("comparar_ofertas", "validar_bncc")
    g.add_edge("validar_bncc", "consultar_politicas")
    g.add_edge("consultar_politicas", "verificar")
    g.add_edge("verificar", "explicar")
    g.add_conditional_edges("explicar", apos_explicar, {"aprovacao_coordenacao": "aprovacao_coordenacao", "finalizar": "finalizar"})
    g.add_edge("aprovacao_coordenacao", "finalizar")
    g.add_edge("esclarecer", END)
    g.add_edge("finalizar", END)
    return g.compile()


# =========================================================== handoff Copiloto → Pedro Escolar
_TAGS_GENERICAS = {"ciencias", "matematica", "lingua", "portuguesa", "sala", "equipamento", "arte", "laboratorio",
                   "material", "materiais", "kit", "kits", "biologia"}
FATOR_USO = {"por_aluno": 1, "por_grupo_2": 2, "por_grupo_4": 4, "por_turma": None}


def materiais_para_plano(pedido: str, plano: dict) -> dict:
    """Deriva, em código, a lista de materiais de um plano de aula e as quantidades pelo nº de alunos (uso por
    aluno/dupla/grupo/turma). Prazo padrão ESC-ORC-01 (21 dias). Dois caminhos, BNCC primeiro:
    (1) item cujo `habilidades_bncc` coincide com as habilidades do plano (o que a BNCC pede);
    (2) item citado no pedido do professor (tags) — entra mesmo sem vínculo e é sinalizado pelo `validar_bncc`.
    Cada item leva os códigos BNCC que o justificam; o pedido leva `habilidades_plano` para o Pedro Escolar."""
    m = re.search(r"(\d+)\s*alunos", pedido)
    alunos = int(m.group(1)) if m else ALUNOS_PADRAO
    texto = " ".join([pedido, plano.get("titulo", ""), " ".join(plano.get("etapas", [])),
                      " ".join(e.get("enunciado", "") for e in plano.get("exercicios", []))])
    q = _radicais(normalizar(pedido)) - {t[:5] for t in _TAGS_GENERICAS}
    habs = [h for h in plano.get("habilidades", []) if COD_BNCC.fullmatch(str(h))]
    itens = []
    for it in catalogo()["itens"]:
        if it["categoria"] not in ("STEM", "material_didatico", "livro_paradidatico"):
            continue
        vinc = vinculo_bncc(it, habs)
        tags = {t[:5] for t in it["tags"] if t not in _TAGS_GENERICAS}
        pedido_cita = it["categoria"] != "livro_paradidatico" and bool(tags & q)
        if vinc or pedido_cita:
            f = FATOR_USO[it["uso"]]
            itens.append({"item_id": it["id"], "descricao": it["nome"], "quantidade": 1 if f is None else math.ceil(alunos / f),
                          "habilidades_bncc": vinc})
    itens.sort(key=lambda i: not i["habilidades_bncc"])   # vinculados à BNCC do plano primeiro
    cep = re.search(r"\b(\d{5})-?(\d{3})\b", pedido)
    return {"itens": itens, "prazo_max_dias": PRAZO_MATERIAIS_AULA, "cep": cep.group(1) + cep.group(2) if cep else None,
            "orcamento_centavos": None, "alunos": alunos, "contexto_plano": texto[:200], "habilidades_plano": habs}


def renderizar_compra(c: dict) -> str:
    if c.get("status") == "esclarecimento":
        return c["mensagem"]
    linhas = []
    for it in c.get("itens", []):
        v = it["vencedora"]
        linhas.append(f"• {it['quantidade']} × {it['nome']} → " + (f"{v['loja']}: {v['total_brl']} (prazo {v['prazo_dias']} dias) [{v['oferta_id']}]"
                                                                  if v else "nenhuma oferta atende")
                      + (f"  · BNCC {', '.join(it['habilidades_bncc'])}" if it.get("habilidades_bncc") else ""))
        for a in it["alternativas"]:
            if not a["atende"]:
                linhas.append(f"    - {a['loja']}: {a['total_brl']} — descartada por {', '.join(ROTULOS[m] for m in a['motivos'])}")
    cep = c.get("cep") or {}
    if cep.get("estado") == "ok":
        linhas.append(f"Entrega: CEP {cep['cep']} → {cep['cidade']}/{cep['uf']} (ViaCEP, modo {cep['modo']}).")
    if c.get("total_brl"):
        linhas.append(f"Total geral: {c['total_brl']}  ·  status: {c['status']}"
                      + (f" (coordenação: {c['coordenacao'].get('coordenador', '-')})" if c.get("coordenacao", {}).get("acao") else ""))
    for a in c.get("alertas_bncc") or []:
        linhas.append(f"⚠ {a}")
    if c.get("explicacao"):
        linhas.append(f"Pedro Escolar: {c['explicacao']}")
    if c.get("politicas"):
        linhas.append("Políticas consultadas: " + ", ".join(p["fonte_id"] for p in c["politicas"]))
    linhas.append(c.get("aviso_ficticio", ""))
    return "\n".join(linhas)
