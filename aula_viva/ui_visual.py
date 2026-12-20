"""Visualizações da interface (Streamlit + Altair) e paleta compartilhada com as figuras do relatório.

Nada aqui decide nota, rota ou compra: só reorganiza dados que os agentes JÁ calcularam
(rodadas do consenso, discrepância INEP, achados do auditor, alternativas do Pedro Escolar, eventos do stream)
para virar gráfico, checklist ou linha do tempo. Funções puras → testáveis sem Streamlit.
"""
from __future__ import annotations

import html
import re
import threading
import time
from typing import Any

import altair as alt
from langchain_core.callbacks import BaseCallbackHandler

# ------------------------------------------------------------------ paleta (UI + docs/figuras)
# Cores de camada = as mesmas dos diagramas docs/diagramas/*_branco.png.
CAMADAS = {
    "guardrails": {"cor": "#E11D48", "fundo": "#FFF1F2", "rotulo": "guardrails"},
    "roteador": {"cor": "#D97706", "fundo": "#FFFBEB", "rotulo": "roteador"},
    "agentes": {"cor": "#7C3AED", "fundo": "#F5F3FF", "rotulo": "agentes"},
    "ferramentas": {"cor": "#059669", "fundo": "#ECFDF5", "rotulo": "ferramentas"},
    "humano": {"cor": "#0891B2", "fundo": "#ECFEFF", "rotulo": "humano (HITL)"},
}
# Séries de dados (UI e matplotlib): A/B/consenso e "antes/depois" usam sempre as mesmas cores.
COR = {
    "a": "#2B6CB0",        # avaliador A (analítica) / referência "v2" / sistema
    "b": "#D08C1A",        # avaliador B (holística) / "v1" / alternativa
    "consenso": "#23423A",  # verde-lousa (consenso, escolha final)
    "neutro": "#9AA5A0",   # referência, descartado
    "alerta": "#C0392B",   # discrepância, estouro de orçamento
    "ok": "#2F855A",
    "tinta": "#1E2A24",
    "grade": "#E3E8E1",
}
FONTE = "Segoe UI, Inter, Helvetica, Arial, sans-serif"

COMP_NOMES = {"C1": "Norma culta", "C2": "Tema e repertório", "C3": "Argumentação",
              "C4": "Coesão", "C5": "Proposta de intervenção"}
COMPETENCIAS = list(COMP_NOMES)
NIVEIS = [0, 40, 80, 120, 160, 200]
LIMITE_COMP, LIMITE_TOTAL = 80, 100        # regra de discrepância INEP (Cartilha 2025, p. 7)
LIMITE_DEBATE = 40                          # acima disso o consenso abre a rodada de ajuste (corretor.consenso)

FAIXAS = [  # (mínimo, nome, cor)
    (900, "Excelente", "#2F855A"), (800, "Muito bom", "#5A9E6F"), (600, "Bom", "#D08C1A"),
    (400, "Regular", "#DD6B20"), (0, "Em desenvolvimento", "#C0392B")]


def _esc(t: Any) -> str:
    return html.escape(str(t if t is not None else ""))


def brl(centavos: int | float | None) -> str:
    if centavos is None:
        return "—"
    s = f"{centavos / 100:,.2f}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def centavos_de_brl(txt: str | None) -> int | None:
    """'R$ 2.677,00' → 267700 (fallback quando a alternativa não traz total_centavos)."""
    if not txt:
        return None
    m = re.search(r"([\d.]+),(\d{2})", txt)
    return int(m.group(1).replace(".", "")) * 100 + int(m.group(2)) if m else None


def tema_altair(ch: alt.Chart) -> alt.Chart:
    return (ch.configure(font=FONTE).configure_view(stroke=None)
            .configure_axis(labelColor=COR["tinta"], titleColor="#55645B", gridColor=COR["grade"],
                            domainColor="#B9C7BC", labelFontSize=12, titleFontSize=12, titleFontWeight="normal")
            .configure_legend(labelColor=COR["tinta"], titleColor="#55645B", labelFontSize=12, orient="top",
                              title=None, symbolType="square")
            .configure_title(color=COR["tinta"], fontSize=14, anchor="start"))


# ------------------------------------------------------------------ 1) corretor: A × B × consenso
def dados_competencias(rodadas: list[dict], notas_finais: dict | None = None) -> list[dict]:
    """Uma linha por competência: notas iniciais de A (analítica) e B (holística), consenso final, |A−B|."""
    por = {r["competencia"]: r for r in rodadas or []}
    linhas = []
    for c in COMPETENCIAS:
        r = por.get(c)
        if not r:
            continue
        ini = r.get("inicial") or {}
        a, b = ini.get("analitica"), ini.get("holistica")
        final = (notas_finais or {}).get(c, r.get("final"))
        dif = abs(a - b) if a is not None and b is not None else 0
        linhas.append({"comp": c, "nome": COMP_NOMES[c], "a": a, "b": b, "consenso": final,
                       "consenso_calc": r.get("final"), "media_ponderada": r.get("media_ponderada"),
                       "apos_debate": r.get("apos_debate"), "pesos": r.get("pesos") or {},
                       "debate": bool(r.get("debate")), "dif": dif, "discrepante": dif > LIMITE_COMP})
    return linhas


def resumo_divergencia(linhas: list[dict]) -> dict:
    tot_a = sum(l["a"] or 0 for l in linhas)
    tot_b = sum(l["b"] or 0 for l in linhas)
    dif_total = abs(tot_a - tot_b)
    comps = [l["comp"] for l in linhas if l["discrepante"]]
    return {"total_a": tot_a, "total_b": tot_b, "dif_total": dif_total, "comps_discrepantes": comps,
            "debates": [l["comp"] for l in linhas if l["debate"]],
            "total_discrepante": dif_total > LIMITE_TOTAL, "discrepante": bool(comps) or dif_total > LIMITE_TOTAL}


def grafico_competencias(linhas: list[dict]) -> alt.LayerChart:
    """Barras agrupadas A × B × consenso por competência; faixa vermelha onde |A−B| > 80 (regra INEP)."""
    series = [("a", "Avaliador A (analítica)"), ("b", "Avaliador B (holística)"), ("consenso", "Consenso ponderado")]
    barras = [{"comp": l["comp"], "serie": rot, "ordem": i, "nota": l[k],
               "detalhe": f"{l['nome']} · |A−B| = {l['dif']}" + (" · debate aberto" if l["debate"] else "")}
              for l in linhas for i, (k, rot) in enumerate(series) if l[k] is not None]
    rot_dif = [{"comp": l["comp"], "txt": f"|A−B| {l['dif']}", "y": 228,
                "cor": "alerta" if l["discrepante"] else ("debate" if l["debate"] else "ok")} for l in linhas]
    faixas = [{"comp": l["comp"]} for l in linhas if l["discrepante"]]
    x = alt.X("comp:N", title=None, sort=COMPETENCIAS, axis=alt.Axis(labelFontWeight="bold", labelAngle=0))
    cor = alt.Color("serie:N", scale=alt.Scale(domain=[s for _, s in series],
                                               range=[COR["a"], COR["b"], COR["consenso"]]))
    base = alt.Chart(alt.Data(values=barras))
    camadas = []
    if faixas:
        camadas.append(alt.Chart(alt.Data(values=faixas)).mark_rect(color=COR["alerta"], opacity=0.12).encode(x=x))
    camadas += [
        base.mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
            x=x, xOffset=alt.XOffset("serie:N", sort=[s for _, s in series]),
            y=alt.Y("nota:Q", title="nota (0–200)", scale=alt.Scale(domain=[0, 240]),
                    axis=alt.Axis(values=NIVEIS)),
            color=cor, tooltip=[alt.Tooltip("serie:N", title="quem"), alt.Tooltip("nota:Q", title="nota"),
                                alt.Tooltip("detalhe:N", title="competência")]),
        base.mark_text(dy=-6, fontSize=11, color=COR["tinta"]).encode(
            x=x, xOffset=alt.XOffset("serie:N", sort=[s for _, s in series]), y="nota:Q", text="nota:Q"),
        alt.Chart(alt.Data(values=rot_dif)).mark_text(fontSize=12, fontWeight="bold").encode(
            x=x, y=alt.Y("y:Q"), text="txt:N",
            color=alt.Color("cor:N", legend=None, scale=alt.Scale(domain=["alerta", "debate", "ok"],
                                                                  range=[COR["alerta"], COR["b"], "#55645B"]))),
    ]
    return tema_altair(alt.layer(*camadas).resolve_scale(color="independent").properties(height=300))


def faixa(total: int) -> tuple[str, str]:
    for minimo, nome, cor in FAIXAS:
        if total >= minimo:
            return nome, cor
    return FAIXAS[-1][1], FAIXAS[-1][2]


def html_gauge(total: int, titulo: str) -> str:
    """Barra de 0 a 1000 segmentada nas faixas, com marcador na nota (o 'velocímetro' horizontal)."""
    nome, cor = faixa(total)
    limites = sorted(FAIXAS)
    segs = []
    for i, (minimo, fnome, fcor) in enumerate(limites):
        maximo = limites[i + 1][0] if i + 1 < len(limites) else 1000
        ativo = minimo <= total < maximo or (total >= 1000 and maximo == 1000)
        segs.append(f'<div class="av-g-seg{" av-g-on" if ativo else ""}" style="flex:{maximo - minimo};'
                    f'--c:{fcor}"><span>{_esc(fnome)}</span><em>{minimo}{"+" if maximo == 1000 else f"–{maximo - 1}"}</em></div>')
    pos = max(0.0, min(100.0, total / 10))
    return (f'<div class="av-gauge"><div class="av-g-top"><span class="av-total">{total}</span>'
            f'<span class="av-g-de">/1000</span><span class="av-g-faixa" style="background:{cor}">{_esc(nome)}</span>'
            f'<span class="av-g-tit">{_esc(titulo)}</span></div>'
            f'<div class="av-g-pista"><div class="av-g-trilho"><i style="width:{pos:.1f}%;background:{cor}"></i></div>'
            f'<div class="av-g-marca" style="left:calc({pos:.1f}% - 7px)"></div></div>'
            f'<div class="av-g-segs">{"".join(segs)}</div></div>')


# ------------------------------------------------------------------ 2) auditor como checklist
def checklist_auditor(*, notas: dict, total: int, achados: list[str], linhas: list[dict],
                      devolutiva: str | None, decisao: dict | None, pendente: bool, degradado: list | None = None) -> list[dict]:
    """Itens {icone, estado ('ok'|'alerta'|'pendente'|'info'), titulo, detalhe} a partir do que o auditor já registrou."""
    itens = []
    div = resumo_divergencia(linhas) if linhas else {"discrepante": False, "dif_total": 0, "comps_discrepantes": []}
    maior = max((l["dif"] for l in linhas), default=0)
    disc_aud = any("discrepância INEP" in a for a in achados)
    if div["discrepante"] or disc_aud:
        partes = []
        if div["comps_discrepantes"]:
            partes.append(f"|A−B| > {LIMITE_COMP} em {', '.join(div['comps_discrepantes'])}")
        partes.append(f"diferença no total {div['dif_total']} (limite {LIMITE_TOTAL})")
        if disc_aud and not div["discrepante"]:
            partes.append("o auditor ainda viu discrepância depois da rodada de ajuste")
        det = "; ".join(partes) + ". O(a) professor(a) faz o papel do 3º avaliador."
        itens.append({"estado": "alerta", "titulo": "Regra de discrepância do INEP", "detalhe": det})
    else:
        itens.append({"estado": "ok", "titulo": "Regra de discrepância do INEP",
                      "detalhe": f"Maior |A−B| = {maior} (limite {LIMITE_COMP}); total {div['dif_total']} (limite {LIMITE_TOTAL})."})
    fora = [a for a in achados if "fora dos níveis" in a or a.startswith("C5:")]
    validas = all(n in NIVEIS for n in notas.values()) and 0 <= total <= 1000
    itens.append({"estado": "ok" if validas and not fora else "alerta", "titulo": "Notas em níveis válidos (0–200, passo 40)",
                  "detalhe": "; ".join(fora) if fora else f"{len(notas)} competências em níveis oficiais; total {total}/1000."})
    if devolutiva and not devolutiva.startswith("Correção rejeitada"):
        faltam = [c for c in notas if c not in devolutiva and f"Competência {c[1]}" not in devolutiva]
        sem_nota = [c for c in notas if c not in faltam and str(notas[c]) not in devolutiva]
        ok = not faltam and not sem_nota
        det = ("Cada competência aparece na devolutiva com a nota publicada." if ok else
               "; ".join(filter(None, [f"não cita {', '.join(faltam)}" if faltam else "",
                                       f"nota não citada em {', '.join(sem_nota)}" if sem_nota else ""])))
        itens.append({"estado": "ok" if ok else "alerta", "titulo": "Coerência nota × devolutiva", "detalhe": det})
    elif pendente:
        itens.append({"estado": "pendente", "titulo": "Coerência nota × devolutiva",
                      "detalhe": "A devolutiva só é escrita depois da decisão humana."})
    if degradado:
        itens.append({"estado": "alerta", "titulo": "Watchdog", "detalhe": "Avaliadas por fallback heurístico: " + ", ".join(degradado)})
    if any("injection" in a for a in achados):
        itens.append({"estado": "alerta", "titulo": "Prompt injection na redação",
                      "detalhe": "Neutralizada pelo guardrail antes dos avaliadores."})
    if pendente:
        itens.append({"estado": "pendente", "titulo": "Decisão humana (HITL)", "detalhe": "Aguardando o(a) professor(a)."})
    elif decisao:
        acao = {"aprovar": "aprovou", "editar": "editou e aprovou", "rejeitar": "rejeitou"}.get(decisao.get("acao"), decisao.get("acao"))
        quem = decisao.get("professor") or decisao.get("coordenador") or "revisor(a)"
        quando = decisao.get("quando", "")
        extra = f" Notas alteradas: {decisao['notas']}." if decisao.get("notas") else ""
        itens.append({"estado": "alerta" if decisao.get("acao") == "rejeitar" else "ok", "titulo": "Decisão humana (HITL)",
                      "detalhe": f"{quem} {acao}" + (f" em {quando}" if quando else "") + "." + extra})
    else:
        itens.append({"estado": "info", "titulo": "Decisão humana (HITL)",
                      "detalhe": "Não exigida: sem discrepância e revisão obrigatória desligada."})
    return itens


ICONES = {"ok": ("✓", "#2F855A"), "alerta": ("!", "#C0392B"), "pendente": ("…", "#0891B2"), "info": ("i", "#55645B")}


def html_checklist(itens: list[dict]) -> str:
    lis = "".join(f'<li class="av-ck-{i["estado"]}"><span class="av-ck-ic" style="background:{ICONES[i["estado"]][1]}">'
                  f'{ICONES[i["estado"]][0]}</span><div><b>{_esc(i["titulo"])}</b><small>{_esc(i["detalhe"])}</small></div></li>'
                  for i in itens)
    return f'<ul class="av-ck">{lis}</ul>'


# ------------------------------------------------------------------ 3) devolutiva por competência
def dividir_devolutiva(txt: str) -> tuple[str, dict[str, str], str]:
    """Separa a devolutiva em (abertura, {C1: trecho, ...}, fechamento). Se não achar as competências, tudo vai na abertura."""
    if not txt:
        return "", {}, ""
    linhas = [l.rstrip() for l in txt.splitlines()]
    padrao = re.compile(r"^\W*(?:\*\*)?\s*(C[1-5]|Compet[êe]ncia\s*([1-5]))\b", re.I)
    partes: dict[str, list[str]] = {}
    abertura, fecho, atual = [], [], None
    for l in linhas:
        m = padrao.match(l.strip())
        if m:
            atual = ("C" + m.group(2)) if m.group(2) else m.group(1).upper()
            partes.setdefault(atual, []).append(l.strip())
        elif atual is None:
            abertura.append(l)
        elif l.strip() and len(partes) == 5 and not l.startswith((" ", "\t")):
            fecho.append(l)
        elif l.strip():
            partes[atual].append(l.strip())
    if not partes:
        return txt.strip(), {}, ""
    limpo = {c: re.sub(r"^[-*•\s]*(\*\*)?", "", "\n".join(v)).strip() for c, v in partes.items()}
    return "\n".join(abertura).strip(), limpo, "\n".join(fecho).strip()


# ------------------------------------------------------------------ 4) Pedro Escolar: total por loja
def dados_lojas(item: dict) -> list[dict]:
    venc = (item.get("vencedora") or {}).get("oferta_id")
    linhas = []
    for a in item.get("alternativas", []):
        tot = a.get("total_centavos") or centavos_de_brl(a.get("total_brl"))
        estado = "Escolhida" if a["oferta_id"] == venc else ("Atende" if a.get("atende") else "Descartada")
        linhas.append({"loja": a["loja"], "total": (tot or 0) / 100, "total_brl": brl(tot), "estado": estado,
                       "oferta_id": a["oferta_id"], "preco_unit": a.get("preco_unitario_centavos"),
                       "frete": a.get("frete_centavos"), "prazo": a.get("prazo_dias"), "motivos": a.get("motivos", [])})
    return sorted(linhas, key=lambda l: l["total"])


def grafico_lojas(linhas: list[dict], orcamento_centavos: int | None, compacto: bool = False) -> alt.LayerChart:
    dom = ["Escolhida", "Atende", "Descartada"]
    base = alt.Chart(alt.Data(values=linhas))
    y = alt.Y("loja:N", sort=[l["loja"] for l in linhas], title=None, axis=alt.Axis(labelLimit=260))
    maximo = max([l["total"] for l in linhas] + [(orcamento_centavos or 0) / 100]) * 1.18
    barras = base.mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4, height=18 if compacto else 22).encode(
        x=alt.X("total:Q", title=None if compacto else "total da loja (preço × quantidade + frete), R$",
                scale=alt.Scale(domain=[0, maximo]),
                axis=alt.Axis(labelExpr="'R$ ' + replace(format(datum.value, ',.0f'), ',', '.')", tickCount=6)),
        y=y, color=alt.Color("estado:N", scale=alt.Scale(domain=dom, range=[COR["consenso"], "#8FB8A8", COR["neutro"]])),
        tooltip=[alt.Tooltip("loja:N"), alt.Tooltip("total_brl:N", title="total"), alt.Tooltip("estado:N")])
    rot = base.mark_text(align="right", dx=-8, fontSize=12, fontWeight="bold", color="#FFFFFF").encode(
        x="total:Q", y=y, text="total_brl:N")
    camadas = [barras, rot]
    if orcamento_centavos:
        o = [{"x": orcamento_centavos / 100, "t": f"orçamento {brl(orcamento_centavos)}"}]
        camadas += [alt.Chart(alt.Data(values=o)).mark_rule(color=COR["alerta"], strokeDash=[6, 4], strokeWidth=2).encode(x="x:Q"),
                    alt.Chart(alt.Data(values=o)).mark_text(color=COR["alerta"], align="right", dx=-4, dy=-8, fontSize=11,
                                                            fontWeight="bold").encode(x="x:Q", y=alt.value(0), text="t:N")]
    # passo fixo por loja (chat e aba): com altura total em pixels o Vega encolhe as faixas e as barras se sobrepõem
    return tema_altair(alt.layer(*camadas).properties(height=alt.Step(28 if compacto else 40)))


# ------------------------------------------------------------------ 5) linha do tempo / medições
CAMADA_DO_NO = {
    "higienizar": "guardrails", "guardrail_entrada": "guardrails", "bloqueado": "guardrails",
    "roteador": "roteador", "responder": "roteador",
    "copiloto": "agentes", "corretor": "agentes", "pedro_escolar": "agentes", "materiais_do_plano": "agentes",
    "planejador": "agentes", "gerador": "agentes", "adaptador_dua": "agentes", "revisor": "agentes",
    "preparar": "agentes", "avaliador": "agentes", "consenso": "agentes", "auditor": "agentes", "devolutiva": "agentes",
    "compor": "agentes", "validar_pedido": "agentes", "interpretar": "agentes", "verificar": "agentes", "explicar": "agentes",
    "buscador_agente": "ferramentas", "ferramentas": "ferramentas", "coletar_habilidades": "ferramentas",
    "coletar_itens": "ferramentas", "consultar_cep": "ferramentas", "comparar_ofertas": "ferramentas",
    "consultar_politicas": "ferramentas", "validar_bncc": "agentes",
    "hitl": "humano", "aprovacao_coordenacao": "humano",
}


def camada(no: str) -> str:
    return CAMADA_DO_NO.get(no.split(".")[-1], "agentes")


class Medidor(BaseCallbackHandler):
    """Callback só de leitura: duração de cada nó do grafo (inclusive subgrafos) e nº de chamadas de LLM."""

    raise_error = False

    def __init__(self):
        self.t0 = time.perf_counter()
        self.abertos: dict[Any, dict] = {}
        self.nos: list[dict] = []
        self.llm = 0
        self._lock = threading.Lock()

    def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, metadata=None, **kw):
        md = metadata or {}
        nome = kw.get("name")
        if not nome or md.get("langgraph_node") != nome or nome.startswith("__"):
            return
        ns = md.get("checkpoint_ns") or md.get("langgraph_checkpoint_ns") or ""
        with self._lock:
            self.abertos[run_id] = {"no": nome, "sub": not ns.startswith(nome + ":"),
                                    "inicio_ms": round((time.perf_counter() - self.t0) * 1000), "t": time.perf_counter()}

    def _fechar(self, run_id, status):
        with self._lock:
            r = self.abertos.pop(run_id, None)
            if r:
                r["ms"] = round((time.perf_counter() - r.pop("t")) * 1000)
                r["status"] = status
                self.nos.append(r)

    def on_chain_end(self, outputs, *, run_id, **kw):
        self._fechar(run_id, "ok")

    def on_chain_error(self, error, *, run_id, **kw):
        self._fechar(run_id, "pausa" if type(error).__name__ == "GraphInterrupt" else "erro")

    def on_chat_model_start(self, serialized, messages, *, run_id, **kw):
        with self._lock:
            self.llm += 1

    def on_llm_start(self, serialized, prompts, *, run_id, **kw):
        with self._lock:
            self.llm += 1

    def resumo(self) -> dict:
        return {"nos": sorted(self.nos, key=lambda r: r["inicio_ms"]), "llm": self.llm,
                "total_ms": round((time.perf_counter() - self.t0) * 1000)}


def agrupar_nos(nos: list[dict]) -> list[dict]:
    """Junta execuções paralelas do mesmo nó (ex.: 10 avaliadores) numa linha: n×, duração = maior."""
    saida: list[dict] = []
    for r in nos:
        ult = saida[-1] if saida else None
        if ult and ult["no"] == r["no"] and ult["sub"] == r["sub"] and ult.get("retomada") == r.get("retomada"):
            ult["n"] += 1
            ult["ms"] = max(ult["ms"], r["ms"])
            if r["status"] != "ok":
                ult["status"] = r["status"]
        else:
            saida.append({**r, "n": 1})
    return saida


ICONE_STATUS = {"ok": ("✓", "#2F855A", "concluído"), "pausa": ("⏸", "#0891B2", "pausado (interrupt)"),
                "erro": ("✕", "#C0392B", "erro"), "retomado": ("↻", "#0891B2", "retomado")}


def _ms(ms: int) -> str:
    return f"{ms:,} ms".replace(",", ".") if ms < 10_000 else f"{ms / 1000:.1f} s".replace(".", ",")


def html_timeline_vertical(nos: list[dict], rotulo) -> str:
    grupos = agrupar_nos(nos)
    maior = max((g["ms"] for g in grupos), default=1) or 1
    lis = []
    retomou = False
    for g in grupos:
        if g.get("retomada") and not retomou:
            retomou = True
            lis.append('<li class="av-vt-sep"><span class="av-vt-ic" style="background:#0891B2">↻</span>'
                       '<span>retomado após a decisão humana (mesma thread, Command(resume=…))</span></li>')
        ic, cor, txt = ICONE_STATUS.get(g["status"], ICONE_STATUS["ok"])
        cam = CAMADAS[camada(g["no"])]
        larg = max(2.0, 100 * g["ms"] / maior)
        nome = rotulo(g["no"]) + (f" ×{g['n']}" if g["n"] > 1 else "")
        lis.append(f'<li class="{"av-vt-sub" if g["sub"] else ""}" title="{_esc(txt)}">'
                   f'<span class="av-vt-ic" style="background:{cor}">{ic}</span>'
                   f'<span class="av-vt-nome" style="border-color:{cam["cor"]}">{_esc(nome)}</span>'
                   f'<span class="av-vt-barra"><i style="width:{larg:.0f}%;background:{cam["cor"]}"></i></span>'
                   f'<span class="av-vt-ms">{_ms(g["ms"])}</span></li>')
    return f'<ol class="av-vt">{"".join(lis)}</ol>'


def html_legenda_camadas() -> str:
    return '<div class="av-leg">' + "".join(
        f'<span><i style="background:{c["cor"]}"></i>{_esc(c["rotulo"])}</span>' for c in CAMADAS.values()) + "</div>"



# ------------------------------------------------------------------ 6) cartões compactos do chat (Assistente)
def cor_nota_comp(n: int) -> str:
    """Cor da nota de UMA competência (0–200): verde ≥160, âmbar 120, vermelho ≤80."""
    return COR["ok"] if n >= 160 else (COR["b"] if n >= 120 else COR["alerta"])


def html_notas_chips(notas: dict) -> str:
    """C1–C5 em cartões com nota /200 e barra proporcional (cor pelo nível)."""
    cards = []
    for c in COMPETENCIAS:
        if c not in notas:
            continue
        n = int(notas[c])
        cor = cor_nota_comp(n)
        cards.append(f'<div class="av-nota" title="{_esc(COMP_NOMES[c])}"><b>{c} · {_esc(COMP_NOMES[c])}</b>'
                     f'<div class="v" style="color:{cor}">{n}<small>/200</small></div>'
                     f'<div class="av-barra"><i style="width:{n / 2:.0f}%;background:{cor}"></i></div></div>')
    return f'<div class="av-notas">{"".join(cards)}</div>'


def html_resumo_exercicios(exercicios: list[dict], limite: int = 140) -> str:
    """Lista compacta dos exercícios do plano: nº, código BNCC, nível e enunciado encurtado."""
    cores = {"fácil": COR["ok"], "médio": COR["b"], "desafio": COR["alerta"]}
    lis = []
    for e in exercicios:
        enun = str(e.get("enunciado") or "")
        enun = enun if len(enun) <= limite else enun[:limite].rsplit(" ", 1)[0] + "…"
        nivel = e.get("nivel", "médio")
        lis.append(f'<li><span class="av-num av-num-p">{_esc(e.get("numero"))}</span>'
                   f'<span class="av-bncc">{_esc(e.get("habilidade"))}</span>'
                   f'<span class="av-nivel" style="background:{cores.get(nivel, COR["neutro"])}">{_esc(nivel)}</span>'
                   f'<span class="av-ex-txt">{_esc(enun)}</span>'
                   f'<span class="av-meta">⏱ {_esc(e.get("tempo_min"))} min</span></li>')
    return f'<ul class="av-exs">{"".join(lis)}</ul>'


def html_chips_bncc(codigos: list[str] | None, com_plano: bool = True) -> str:
    """Linha de chips com as habilidades BNCC do plano que justificam o item (política ESC-BNCC-01).
    Sem código: aviso âmbar (sem vínculo com o plano, ou pedido direto sem plano = não verificado)."""
    if codigos:
        chips = "".join(f'<span class="av-bncc">{_esc(c)}</span>' for c in codigos)
        return f'<div class="av-of-bncc"><span class="av-of-bncc-rot">Habilidade do plano</span>{chips}</div>'
    txt = "Sem vínculo com a BNCC do plano" if com_plano else "Vínculo BNCC não verificado (pedido sem plano)"
    return f'<div class="av-of-bncc"><span class="av-bncc-alerta">⚠ {txt}</span></div>'


def html_oferta(item: dict, com_plano: bool | None = None) -> str:
    """Cartão da melhor oferta de um item (a vencedora do Pedro Escolar) + quanto economiza contra a 2ª que atende.
    `com_plano` (True/False) acrescenta os chips BNCC do item; None = sem a linha BNCC."""
    v = item.get("vencedora")
    tit = f'{_esc(item.get("quantidade"))} × {_esc(item.get("nome"))}'
    bncc = "" if com_plano is None else html_chips_bncc(item.get("habilidades_bncc"), com_plano)
    if not v:
        return (f'<div class="av-oferta av-oferta-nada"><div class="av-of-item">{tit}</div>'
                f'<div class="av-of-loja">Nenhuma loja atende às regras do pedido</div>{bncc}</div>')
    linhas = dados_lojas(item)
    atendem = [l for l in linhas if l["estado"] in ("Escolhida", "Atende")]
    seg = next((l for l in atendem if l["oferta_id"] != v.get("oferta_id")), None)
    tot_v = next((l["total"] for l in linhas if l["oferta_id"] == v.get("oferta_id")), None)
    econ = ""
    if seg and tot_v is not None and seg["total"] > tot_v:
        econ = f'<span class="av-of-econ">{brl(round((seg["total"] - tot_v) * 100))} a menos que {_esc(seg["loja"])}</span>'
    desc = sum(l["estado"] == "Descartada" for l in linhas)
    return (f'<div class="av-oferta"><div class="av-of-item">{tit}</div>'
            f'<div class="av-of-linha"><span class="av-of-loja">{_esc(v.get("loja"))}</span>'
            f'<span class="av-of-total">{_esc(v.get("total_brl"))}</span></div>'
            f'<div class="av-of-meta"><span>🚚 {_esc(v.get("prazo_dias"))} dias</span>'
            f'<span>{len(linhas)} lojas comparadas · {desc} descartada(s)</span>{econ}</div>{bncc}</div>')
