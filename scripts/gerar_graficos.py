"""Gera as figuras do relatório a partir das evidências reais em docs/evidencias/*.json.

    uv run python scripts/gerar_graficos.py   → docs/figuras/*.png + docs/evidencias/consenso_pesos.json

Estilo único para todas as figuras (mesma paleta da interface, `aula_viva/ui_visual.py`):
    verde-lousa = Aula Viva / versão final (v2, depois) · âmbar = versão anterior (v1, antes) ·
    cinza = referência / linha de base · azul = terceira série.
Cada figura tem título, rótulos nos dois eixos e valores escritos nas barras (vírgula decimal).
"""
import json
import pathlib
import statistics
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from aula_viva.corretor import COMPETENCIAS, ajustar_nivel  # noqa: E402
from aula_viva.ui_visual import COR  # noqa: E402

EV = RAIZ / "docs/evidencias"
FIG = RAIZ / "docs/figuras"
FIG.mkdir(parents=True, exist_ok=True)

NOSSO, ANTES, REF, TERC = COR["consenso"], COR["b"], COR["neutro"], COR["a"]
TINTA = COR["tinta"]
plt.rcParams.update({
    "figure.dpi": 150, "savefig.dpi": 150, "savefig.bbox": "tight", "savefig.pad_inches": 0.08,
    "font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 9, "text.color": TINTA,
    "axes.titlesize": 10.5, "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.titlepad": 8,
    "axes.labelsize": 8.5, "axes.labelcolor": "#55645B", "axes.edgecolor": "#B9C7BC",
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True,
    "grid.color": COR["grade"], "grid.linewidth": 0.7, "xtick.color": TINTA, "ytick.color": TINTA,
    "legend.frameon": False, "legend.fontsize": 8, "figure.titlesize": 11, "figure.titleweight": "bold",
})


def carregar(n):
    p = EV / n
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def num(v, casas=0, suf=""):
    s = f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s + suf


def rotular(ax, fmt=lambda v: num(v), horizontal=False, tam=7.5):
    for p in ax.patches:
        if horizontal:
            v = p.get_width()
            ax.text(v + ax.get_xlim()[1] * 0.01, p.get_y() + p.get_height() / 2, fmt(v), va="center", fontsize=tam)
        else:
            v = p.get_height()
            ax.text(p.get_x() + p.get_width() / 2, v, fmt(v), ha="center", va="bottom", fontsize=tam)


def grade_y(ax):
    ax.grid(axis="x", visible=False)


def grade_x(ax):
    ax.grid(axis="y", visible=False)


def _br(v, _pos=None):
    s = f"{v:,.2f}".rstrip("0").rstrip(".")
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def salvar(fig, nome):
    # eixos numéricos em pt-BR (vírgula decimal, ponto de milhar); eixos de categorias ficam como estão
    from matplotlib.ticker import FuncFormatter, ScalarFormatter
    for ax in fig.axes:
        for eixo in (ax.xaxis, ax.yaxis):
            if isinstance(eixo.get_major_formatter(), ScalarFormatter):
                eixo.set_major_formatter(FuncFormatter(_br))
    fig.savefig(FIG / nome, facecolor="white")
    plt.close(fig)
    print("ok", nome)


av = carregar("avaliacao_gemini.json")

# 1) notas do sistema × referência
if av and "corretor" in av:
    L = av["corretor"]["linhas"]
    ids = [l["id"] for l in L]
    x = range(len(L))
    fig, ax = plt.subplots(figsize=(7.5, 3.3))
    ax.bar([i - 0.2 for i in x], [l["ref_total"] for l in L], 0.4, label="referência (sintética)", color=REF)
    ax.bar([i + 0.2 for i in x], [l["total"] for l in L], 0.4, label="Aula Viva (Gemini)", color=NOSSO)
    for i, l in enumerate(L):
        if l["hitl"]:
            ax.text(i + 0.2, l["total"] + 18, "HITL", ha="center", fontsize=7, color=TERC, fontweight="bold")
    ax.set_xticks(list(x), ids)
    ax.set_ylim(0, 1100)
    ax.set_xlabel("redação do conjunto sintético")
    ax.set_ylabel("nota total (0–1000)")
    ax.set_title(f"Correção: sistema × referência (erro abs. médio "
                 f"{num(av['corretor']['agregado']['resposta.erro_abs_total'])} pts)")
    ax.legend(loc="upper center", ncol=2, bbox_to_anchor=(0.5, -0.2))
    grade_y(ax)
    salvar(fig, "f1_notas_vs_referencia.png")

    # 2) consenso: recalcula offline com pesos iguais × calibrados sobre AS MESMAS avaliações
    pesos_cal = json.loads((RAIZ / "data/pesos_consenso.json").read_text(encoding="utf-8"))["pesos"]
    res = {}
    for nome, pesos in (("só analítica", {"analitica": 1, "holistica": 0}), ("só holística", {"analitica": 0, "holistica": 1}),
                        ("consenso pesos iguais", {"analitica": .5, "holistica": .5}), ("consenso calibrado", pesos_cal)):
        erros = []
        for l in L:
            for r in l["rodadas"]:
                n = r.get("apos_debate", r["inicial"])
                v = ajustar_nivel(sum(n[p] * pesos[p] for p in n) / sum(pesos[p] for p in n))
                erros.append(abs(v - l["ref"][r["competencia"]]))
        res[nome] = round(statistics.mean(erros), 1)
    debates = sum(r["debate"] for l in L for r in l["rodadas"])
    (EV / "consenso_pesos.json").write_text(json.dumps({"mae_por_competencia": res, "pesos_calibrados": pesos_cal,
                                                        "debates": debates, "total_pares": len(L) * 5}, indent=2, ensure_ascii=False),
                                            encoding="utf-8")
    fig, ax = plt.subplots(figsize=(6.4, 2.8))
    ax.barh(list(res), list(res.values()), color=[REF, REF, ANTES, NOSSO], height=0.6)
    ax.set_xlim(0, max(res.values()) * 1.18)
    rotular(ax, lambda v: num(v, 1), horizontal=True)
    ax.invert_yaxis()
    ax.set_xlabel("erro absoluto médio por competência (pts, menor = melhor)")
    ax.set_ylabel("forma de combinar as 2 leituras")
    ax.set_title(f"Consenso ponderado (rodada de ajuste em {debates}/{len(L) * 5} pares)")
    grade_x(ax)
    salvar(fig, "f2_consenso.png")

    # 3) granularidades
    agg = av["corretor"]["agregado"]
    ks = [k for k in agg if k != "resposta.erro_abs_total"]
    extra = {"passo.roteamento_v2": av["rota"]["acc_v2"]} if "rota" in av else {}
    if "planos" in av:
        extra |= {"trajetoria.copiloto": av["planos"]["resumo"]["pe"]["trajetoria.copiloto"],
                  "passo.codigos_bncc_validos": av["planos"]["resumo"]["pe"]["passo.codigos_bncc_validos"]}
    nomes = ks + list(extra)
    vals = [agg[k] for k in ks] + list(extra.values())
    cores = [TERC if k.startswith("resposta") else ANTES if k.startswith("passo") else NOSSO for k in nomes]
    fig, ax = plt.subplots(figsize=(7.2, 0.32 * len(nomes) + 1.3))
    ax.barh(nomes, vals, color=cores, height=0.62)
    ax.set_xlim(0, 1.14)
    rotular(ax, lambda v: num(v * 100, 0, "%"), horizontal=True)
    ax.invert_yaxis()
    ax.set_xlabel("taxa de acerto (0–1)")
    ax.set_ylabel("métrica")
    ax.legend(handles=[Patch(color=TERC, label="resposta"), Patch(color=ANTES, label="passo"),
                       Patch(color=NOSSO, label="trajetória")], loc="lower right", ncol=3, bbox_to_anchor=(1, 1.0))
    ax.set_title("Avaliação em 3 granularidades", pad=18)
    grade_x(ax)
    salvar(fig, "f3_granularidades.png")

# 4) router v1 × v2
if av and "rota" in av:
    fig, ax = plt.subplots(figsize=(4.4, 2.8))
    ax.bar(["v1 if/else", "v2 Agent Router"], [av["rota"]["acc_v1"], av["rota"]["acc_v2"]], color=[ANTES, NOSSO], width=0.55)
    ax.set_ylim(0, 1.15)
    rotular(ax, lambda v: num(v * 100, 0, "%"), tam=9)
    ax.set_xlabel("versão do roteador")
    ax.set_ylabel("acurácia (0–1)")
    ax.set_title("Acurácia de roteamento (20 pedidos)")
    grade_y(ax)
    salvar(fig, "f4_router.png")

# 5) ReAct × P&E
if av and "planos" in av:
    r = av["planos"]["resumo"]
    met = [("latência média", "segundos", "lat_media_s"), ("chamadas LLM", "nº por pedido", "chamadas_llm_media"),
           ("tokens", "mil por pedido", "tokens_medios")]
    fig, axs = plt.subplots(1, 3, figsize=(7.6, 2.9))
    for ax, (nome, unid, k) in zip(axs, met):
        vals = [r["react"][k], r["pe"][k]]
        if k == "tokens_medios":
            vals = [v / 1000 for v in vals]
        ax.bar(["ReAct", "P&E +\nReflexion"], vals, color=[ANTES, NOSSO], width=0.6)
        ax.set_ylim(0, max(vals) * 1.22)
        rotular(ax, lambda v: num(v, 1))
        ax.set_title(nome, fontsize=9)
        ax.set_ylabel(unid)
        grade_y(ax)
    fig.suptitle("Copiloto: ReAct puro × Plan-and-Execute (10 pedidos, Gemini)", x=0.01, ha="left")
    fig.supxlabel("arquitetura do agente", fontsize=8.5, color="#55645B")
    fig.tight_layout()
    salvar(fig, "f5_react_vs_pe.png")

# 6) erro de produção
antes = [json.loads(x) for x in (EV / "erro_producao/ANTES_redacao_R07.jsonl").read_text(encoding="utf-8").splitlines()]
depois = [json.loads(x) for x in (EV / "erro_producao/DEPOIS_redacao_R07.jsonl").read_text(encoding="utf-8").splitlines()]


def tok(regs):
    return sum((r.get("usage") or {}).get("total_tokens", 0) for r in regs)


fig, axs = plt.subplots(1, 2, figsize=(6.8, 2.9))
for ax, vals, tit, unid in ((axs[0], [sum(r["tipo"] == "llm" for r in antes), sum(r["tipo"] == "llm" for r in depois)],
                             "chamadas LLM visíveis no trace", "nº de chamadas"),
                            (axs[1], [tok(antes), tok(depois)], "tokens contabilizados", "tokens")):
    ax.bar(["antes da\ncorreção", "depois da\ncorreção"], vals, color=[ANTES, NOSSO], width=0.55)
    ax.set_ylim(0, max(vals) * 1.2)
    rotular(ax)
    ax.set_title(tit, fontsize=9)
    ax.set_ylabel(unid)
    grade_y(ax)
fig.suptitle("Erro real de produção: chamadas dos avaliadores fora do trace (R07)", x=0.01, ha="left")
fig.tight_layout()
salvar(fig, "f6_erro_producao.png")

# 7) double-texting
dt = carregar("double_texting.json")
if dt:
    fig, ax = plt.subplots(figsize=(7.2, 2.9))
    nomes = [d["estrategia"] for d in dt]
    ax.barh(nomes, [d["execucoes_llm"] for d in dt], color=[NOSSO if "aula_viva" in n else REF for n in nomes], height=0.6)
    for i, d in enumerate(dt):
        ax.text(d["execucoes_llm"] + 0.05, i, f"2º pedido: {d['pedido2']} · {num(d['tempo_total_s'], 1)} s",
                va="center", fontsize=7.5)
    ax.invert_yaxis()
    ax.set_xlabel("execuções do grafo (custo)")
    ax.set_ylabel("estratégia")
    ax.set_xlim(0, 3.9)
    ax.set_title("Double-texting: 2º pedido 0,5 s depois, na mesma thread")
    grade_x(ax)
    salvar(fig, "f7_double_texting.png")

# 8) AgentTool e frameworks
at, fw = carregar("agenttool.json"), carregar("frameworks_c1.json")
if at and fw:
    fig, axs = plt.subplots(1, 2, figsize=(7.6, 3.0), gridspec_kw={"width_ratios": [1.4, 1]})
    rs = at["resumo"]
    xs = [0, 1]
    axs[0].bar([x - 0.2 for x in xs], [rs["v1_mae"], rs["v1_lat"]], 0.4, color=ANTES, label="v1 monolítico")
    axs[0].bar([x + 0.2 for x in xs], [rs["v2_mae"], rs["v2_lat"]], 0.4, color=NOSSO, label="v2 AgentTool")
    axs[0].set_xticks(xs, ["erro abs. médio (pts)", "latência (s)"])
    axs[0].set_ylim(0, max(rs["v1_mae"], rs["v2_mae"], rs["v1_lat"], rs["v2_lat"]) * 1.3)
    axs[0].set_title("Redesenho hierárquico (10 redações)", fontsize=9)
    axs[0].set_ylabel("valor (menor = melhor)")
    axs[0].legend(loc="upper right")
    f = fw["resumo"]
    axs[1].bar(["LangGraph", "Google ADK"], [f["mae_langgraph"], f["mae_adk"]], color=[NOSSO, TERC], width=0.55)
    axs[1].set_ylim(0, max(f["mae_langgraph"], f["mae_adk"]) * 1.25)
    axs[1].set_title(f"Avaliador C1 em 2 frameworks\n(concordância exata {num(f['concordancia_exata'] * 100, 0, '%')})", fontsize=9)
    axs[1].set_ylabel("erro abs. médio C1 (pts)")
    for ax in axs:
        rotular(ax, lambda v: num(v, 1))
        grade_y(ax)
    fig.supxlabel("métrica / framework", fontsize=8.5, color="#55645B")
    fig.tight_layout()
    salvar(fig, "f8_agenttool_frameworks.png")

# 9) consenso v1 (debate livre) × v2 (ConsensusAdjustment em direção à média ponderada)
v1d = carregar("avaliacao_gemini_v1_debate_livre.json")
if v1d and av:
    def vies(d):
        L = d["corretor"]["linhas"]
        return [statistics.mean(l["notas"][c] - l["ref"][c] for l in L) for c in COMPETENCIAS]
    fig, axs = plt.subplots(1, 2, figsize=(7.6, 3.0), gridspec_kw={"width_ratios": [1, 1.5]})
    e1, e2 = v1d["corretor"]["agregado"]["resposta.erro_abs_total"], av["corretor"]["agregado"]["resposta.erro_abs_total"]
    axs[0].bar(["v1 debate\nlivre", "v2 ajuste\nponderado"], [e1, e2], color=[ANTES, NOSSO], width=0.55)
    axs[0].set_ylim(0, max(e1, e2) * 1.25)
    rotular(axs[0])
    axs[0].set_title("erro abs. médio da nota total", fontsize=9)
    axs[0].set_ylabel("pontos (menor = melhor)")
    xs = range(5)
    axs[1].bar([i - 0.2 for i in xs], vies(v1d), 0.4, color=ANTES, label="v1 debate livre")
    axs[1].bar([i + 0.2 for i in xs], vies(av), 0.4, color=NOSSO, label="v2 ajuste ponderado")
    axs[1].axhline(0, color=TINTA, lw=0.8)
    axs[1].set_xticks(list(xs), COMPETENCIAS)
    axs[1].set_title("viés médio por competência (sistema − referência)", fontsize=9)
    axs[1].set_ylabel("pontos (+ = nota inflada)")
    axs[1].set_xlabel("competência ENEM")
    axs[1].legend(loc="upper center", bbox_to_anchor=(0.5, -0.24), ncol=2, fontsize=7)
    for ax in axs:
        grade_y(ax)
    fig.suptitle("Consenso v1 × v2 (10 redações, Gemini)", x=0.01, ha="left")
    fig.tight_layout()
    salvar(fig, "f9_consenso_v1_v2.png")

# 10) Pedro Escolar: avaliação real (v1 → v2) e onde o LLM entra no trace real (tokens por nó)
pv1, pv2 = carregar("pedro_escolar_avaliacao_gemini_v1_um_projetor.json"), carregar("pedro_escolar_avaliacao_gemini.json")
ls_txt = EV / "pedro_escolar_langsmith.txt"
if pv1 and pv2 and ls_txt.exists():
    import re as _re
    fig, axs = plt.subplots(1, 2, figsize=(7.8, 3.3), gridspec_kw={"width_ratios": [1, 1.35]})
    ks = ["pedro.recomendacao_correta", "pedro.total_correto", "pedro.aprovacao_correta"]
    rot = ["oferta\ncorreta", "total\nexato", "HITL\ncorreto"]
    xs = range(len(ks))
    axs[0].bar([i - 0.2 for i in xs], [pv1["resumo"][k] for k in ks], 0.4, color=ANTES, label="v1 (\"um projetor\" sem qtd)")
    axs[0].bar([i + 0.2 for i in xs], [pv2["resumo"][k] for k in ks], 0.4, color=NOSSO, label="v2 (regra \"um/uma\" = 1)")
    axs[0].set_xticks(list(xs), rot)
    axs[0].set_ylim(0, 1.2)
    axs[0].set_ylabel("taxa de acerto (0–1)")
    axs[0].set_title("5 pedidos reais (Gemini)", fontsize=9)
    axs[0].legend(fontsize=6.8, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=1)
    grade_y(axs[0])
    nos, atual = {}, None
    ordem = ["roteador", "interpretar", "validar_pedido", "buscador_agente", "coletar_itens", "consultar_cep",
             "comparar_ofertas", "consultar_politicas", "verificar", "explicar", "aprovacao_coordenacao"]
    for l in ls_txt.read_text(encoding="utf-8").splitlines():
        m = _re.match(r"\s*- (\w+) \[chain\]", l)
        if m and m.group(1) in ordem:
            atual = m.group(1)
            nos.setdefault(atual, 0)
        t = _re.search(r"ChatGoogleGenerativeAI \[llm\] tokens=(\d+)", l)
        if t and atual:
            nos[atual] += int(t.group(1))
    ys = [n for n in ordem if n in nos]
    mx = max(nos.values())
    axs[1].barh(ys, [nos[n] for n in ys], color=[ANTES if nos[n] else NOSSO for n in ys], height=0.62)
    axs[1].set_xlim(0, mx * 1.6)
    for i, n in enumerate(ys):
        rot_n = num(nos[n]) if nos[n] else ("só embedding (RAG)" if n == "consultar_politicas" else "código (0 LLM)")
        axs[1].text(nos[n] + mx * 0.02, i, rot_n, va="center", fontsize=7)
    axs[1].invert_yaxis()
    axs[1].set_title("tokens de LLM por nó (trace real)", fontsize=9)
    axs[1].set_xlabel("tokens")
    axs[1].set_ylabel("nó do subgrafo")
    grade_x(axs[1])
    fig.suptitle("Pedro Escolar: acerto e custo de LLM", x=0.01, ha="left")
    fig.tight_layout()
    salvar(fig, "f10_pedro_escolar.png")

print("figuras em", FIG, sorted(p.name for p in FIG.glob("*.png")))
