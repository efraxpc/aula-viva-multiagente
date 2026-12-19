"""Gera as figuras do relatório a partir das evidências reais em docs/evidencias/*.json.

    uv run python scripts/gerar_graficos.py   → docs/figuras/*.png + docs/evidencias/consenso_pesos.json
"""
import json
import pathlib
import statistics
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from aula_viva.corretor import COMPETENCIAS, ajustar_nivel  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parent.parent
EV = RAIZ / "docs/evidencias"
FIG = RAIZ / "docs/figuras"
FIG.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({"figure.dpi": 130, "font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
AZ, LA, CI, VE = "#1f4e79", "#e07b39", "#8c8c8c", "#3a923a"


def carregar(n):
    p = EV / n
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


av = carregar("avaliacao_gemini.json")

# 1) notas do sistema × referência
if av and "corretor" in av:
    L = av["corretor"]["linhas"]
    ids = [l["id"] for l in L]
    x = range(len(L))
    fig, ax = plt.subplots(figsize=(7.5, 3.2))
    ax.bar([i - 0.2 for i in x], [l["ref_total"] for l in L], 0.4, label="referência (sintética)", color=CI)
    ax.bar([i + 0.2 for i in x], [l["total"] for l in L], 0.4, label="Aula Viva (Gemini)", color=AZ)
    for i, l in enumerate(L):
        if l["hitl"]:
            ax.text(i + 0.2, l["total"] + 15, "HITL", ha="center", fontsize=7, color=LA)
    ax.set_xticks(list(x), ids)
    ax.set_ylabel("nota total (0–1000)")
    ax.set_title(f"Correção: sistema × referência — erro abs. médio {av['corretor']['agregado']['resposta.erro_abs_total']:.0f} pts")
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG / "f1_notas_vs_referencia.png")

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
    fig, ax = plt.subplots(figsize=(6, 2.8))
    ax.barh(list(res), list(res.values()), color=[CI, CI, LA, AZ])
    for i, v in enumerate(res.values()):
        ax.text(v + 0.5, i, f"{v}", va="center")
    ax.set_xlabel("erro absoluto médio por competência (pts)")
    ax.set_title(f"Consenso ponderado (debate em {debates}/{len(L) * 5} pares)")
    fig.tight_layout()
    fig.savefig(FIG / "f2_consenso.png")

    # 3) granularidades
    agg = av["corretor"]["agregado"]
    ks = [k for k in agg if k != "resposta.erro_abs_total"]
    fig, ax = plt.subplots(figsize=(7, 3))
    cores = [AZ if k.startswith("resposta") else LA if k.startswith("passo") else VE for k in ks]
    extra = {"passo.roteamento_v2": av["rota"]["acc_v2"]} if "rota" in av else {}
    if "planos" in av:
        extra |= {"trajetoria.copiloto": av["planos"]["resumo"]["pe"]["trajetoria.copiloto"],
                  "passo.codigos_bncc_validos": av["planos"]["resumo"]["pe"]["passo.codigos_bncc_validos"]}
    nomes = ks + list(extra)
    vals = [agg[k] for k in ks] + list(extra.values())
    cores += [LA if k.startswith("passo") else VE for k in extra]
    ax.barh(nomes, vals, color=cores)
    ax.set_xlim(0, 1.05)
    ax.set_title("3 granularidades — azul: resposta · laranja: passo · verde: trajetória", fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG / "f3_granularidades.png")

# 4) router v1 × v2
if av and "rota" in av:
    fig, ax = plt.subplots(figsize=(4.2, 2.6))
    ax.bar(["v1 if/else", "v2 Agent Router"], [av["rota"]["acc_v1"], av["rota"]["acc_v2"]], color=[CI, AZ])
    for i, v in enumerate([av["rota"]["acc_v1"], av["rota"]["acc_v2"]]):
        ax.text(i, v + 0.02, f"{v:.0%}", ha="center")
    ax.set_ylim(0, 1.1)
    ax.set_title("Acurácia de roteamento (20 pedidos)")
    fig.tight_layout()
    fig.savefig(FIG / "f4_router.png")

# 5) ReAct × P&E
if av and "planos" in av:
    r = av["planos"]["resumo"]
    met = [("latência média (s)", "lat_media_s"), ("chamadas LLM", "chamadas_llm_media"), ("tokens (mil)", "tokens_medios")]
    fig, axs = plt.subplots(1, 3, figsize=(7.5, 2.6))
    for ax, (nome, k) in zip(axs, met):
        vals = [r["react"][k], r["pe"][k]]
        if k == "tokens_medios":
            vals = [v / 1000 for v in vals]
        ax.bar(["ReAct", "P&E+Reflexion"], vals, color=[CI, AZ])
        ax.set_title(nome)
        for i, v in enumerate(vals):
            ax.text(i, v, f"{v:.1f}", ha="center", va="bottom")
    fig.suptitle("Copiloto: ReAct puro × Plan-and-Execute (10 pedidos, Gemini)")
    fig.tight_layout()
    fig.savefig(FIG / "f5_react_vs_pe.png")

# 6) erro de produção
antes = [json.loads(x) for x in (EV / "erro_producao/ANTES_redacao_R07.jsonl").read_text(encoding="utf-8").splitlines()]
depois = [json.loads(x) for x in (EV / "erro_producao/DEPOIS_redacao_R07.jsonl").read_text(encoding="utf-8").splitlines()]


def tok(regs):
    return sum((r.get("usage") or {}).get("total_tokens", 0) for r in regs)


fig, axs = plt.subplots(1, 2, figsize=(6.5, 2.6))
axs[0].bar(["antes", "depois"], [sum(r["tipo"] == "llm" for r in antes), sum(r["tipo"] == "llm" for r in depois)], color=[LA, AZ])
axs[0].set_title("chamadas LLM visíveis no trace")
axs[1].bar(["antes", "depois"], [tok(antes), tok(depois)], color=[LA, AZ])
axs[1].set_title("tokens contabilizados")
for ax in axs:
    for p in ax.patches:
        ax.text(p.get_x() + p.get_width() / 2, p.get_height(), f"{p.get_height():.0f}", ha="center", va="bottom")
fig.suptitle("Erro real de produção: chamadas dos avaliadores fora do trace")
fig.tight_layout()
fig.savefig(FIG / "f6_erro_producao.png")

# 7) double-texting
dt = carregar("double_texting.json")
if dt:
    fig, ax = plt.subplots(figsize=(7, 2.8))
    nomes = [d["estrategia"] for d in dt]
    ax.barh(nomes, [d["execucoes_llm"] for d in dt], color=[AZ if "aula_viva" in n else CI for n in nomes])
    for i, d in enumerate(dt):
        ax.text(d["execucoes_llm"] + 0.05, i, f"p2={d['pedido2']} | {d['tempo_total_s']}s", va="center", fontsize=7)
    ax.set_xlabel("execuções do grafo (custo)")
    ax.set_xlim(0, 3.5)
    ax.set_title("Double-texting: 2º pedido 0,5 s depois, mesma thread")
    fig.tight_layout()
    fig.savefig(FIG / "f7_double_texting.png")

# 8) AgentTool e frameworks
at, fw = carregar("agenttool.json"), carregar("frameworks_c1.json")
if at and fw:
    fig, axs = plt.subplots(1, 2, figsize=(7.5, 2.8))
    rs = at["resumo"]
    axs[0].bar(["v1 monolítico\nMAE", "v2 AgentTool\nMAE", "v1 lat (s)", "v2 lat (s)"],
               [rs["v1_mae"], rs["v2_mae"], rs["v1_lat"], rs["v2_lat"]], color=[CI, AZ, CI, AZ])
    axs[0].set_title("Redesenho hierárquico (10 redações)")
    f = fw["resumo"]
    axs[1].bar(["LangGraph\nMAE C1", "Google ADK\nMAE C1"], [f["mae_langgraph"], f["mae_adk"]], color=[AZ, LA])
    axs[1].set_title(f"Avaliador C1 em 2 frameworks (concordância {f['concordancia_exata']:.0%})")
    for ax in axs:
        for p in ax.patches:
            ax.text(p.get_x() + p.get_width() / 2, p.get_height(), f"{p.get_height():.1f}", ha="center", va="bottom")
    fig.tight_layout()
    fig.savefig(FIG / "f8_agenttool_frameworks.png")
print("figuras em", FIG, sorted(p.name for p in FIG.glob("*.png")))

# 9) consenso v1 (debate livre) × v2 (ConsensusAdjustment em direção à média ponderada)
v1 = carregar("avaliacao_gemini_v1_debate_livre.json")
if v1 and av:
    def vies(d):
        L = d["corretor"]["linhas"]
        return [statistics.mean(l["notas"][c] - l["ref"][c] for l in L) for c in COMPETENCIAS]
    fig, axs = plt.subplots(1, 2, figsize=(7.5, 2.8))
    axs[0].bar(["v1 debate livre", "v2 ajuste ponderado"],
               [v1["corretor"]["agregado"]["resposta.erro_abs_total"], av["corretor"]["agregado"]["resposta.erro_abs_total"]], color=[LA, AZ])
    axs[0].set_title("erro abs. médio da nota total")
    for p in axs[0].patches:
        axs[0].text(p.get_x() + p.get_width() / 2, p.get_height(), f"{p.get_height():.0f}", ha="center", va="bottom")
    xs = range(5)
    axs[1].bar([i - 0.2 for i in xs], vies(v1), 0.4, color=LA, label="v1")
    axs[1].bar([i + 0.2 for i in xs], vies(av), 0.4, color=AZ, label="v2")
    axs[1].axhline(0, color="k", lw=0.6)
    axs[1].set_xticks(list(xs), COMPETENCIAS)
    axs[1].set_title("viés médio por competência (sistema − ref.)")
    axs[1].legend(frameon=False, fontsize=7)
    fig.tight_layout()
    fig.savefig(FIG / "f9_consenso_v1_v2.png")
    print("f9 ok")


# 10) Pedro Escolar: avaliação real (v1 → v2) e onde o LLM entra no trace real (tokens por nó)
pv1, pv2 = carregar("pedro_escolar_avaliacao_gemini_v1_um_projetor.json"), carregar("pedro_escolar_avaliacao_gemini.json")
ls_txt = EV / "pedro_escolar_langsmith.txt"
if pv1 and pv2 and ls_txt.exists():
    import re as _re
    fig, axs = plt.subplots(1, 2, figsize=(7.5, 2.9), gridspec_kw={"width_ratios": [1, 1.3]})
    ks = ["pedro.recomendacao_correta", "pedro.total_correto", "pedro.aprovacao_correta"]
    rot = ["oferta\ncorreta", "total\nexato", "HITL\ncorreto"]
    xs = range(len(ks))
    axs[0].bar([i - 0.2 for i in xs], [pv1["resumo"][k] for k in ks], 0.4, color=LA, label="v1 (\"um projetor\" → sem qtd)")
    axs[0].bar([i + 0.2 for i in xs], [pv2["resumo"][k] for k in ks], 0.4, color=AZ, label="v2 (regra \"um/uma\" = 1)")
    axs[0].set_xticks(list(xs), rot)
    axs[0].set_ylim(0, 1.15)
    axs[0].set_title("5 pedidos reais (Gemini)")
    axs[0].legend(frameon=False, fontsize=6.5, loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=1)
    linhas = ls_txt.read_text(encoding="utf-8").splitlines()
    nos, atual = {}, None
    ordem = ["roteador", "interpretar", "validar_pedido", "buscador_agente", "coletar_itens", "consultar_cep",
             "comparar_ofertas", "consultar_politicas", "verificar", "explicar", "aprovacao_coordenacao"]
    for l in linhas:
        m = _re.match(r"\s*- (\w+) \[chain\]", l)
        if m and m.group(1) in ordem:
            atual = m.group(1)
            nos.setdefault(atual, 0)
        t = _re.search(r"ChatGoogleGenerativeAI \[llm\] tokens=(\d+)", l)
        if t and atual:
            nos[atual] += int(t.group(1))
    ys = [n for n in ordem if n in nos]
    axs[1].barh(ys, [nos[n] for n in ys], color=[LA if nos[n] else VE for n in ys])
    for i, n in enumerate(ys):
        rot_n = f"{nos[n]}" if nos[n] else ("só embedding (RAG)" if n == "consultar_politicas" else "código (0 LLM)")
        axs[1].text(nos[n] + 10, i, rot_n, va="center", fontsize=7)
    axs[1].invert_yaxis()
    axs[1].set_title("tokens de LLM por nó (trace real)")
    axs[1].set_xlim(0, max(nos.values()) * 1.45)
    fig.tight_layout()
    fig.savefig(FIG / "f10_pedro_escolar.png")
    print("f10 ok")
