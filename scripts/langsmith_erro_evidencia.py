"""R23 — lê pela API do LangSmith os traces ANTES/DEPOIS gravados por `reproduzir_erro_producao.py`,
conta as chamadas de LLM dentro da árvore de cada correção, procura chamadas "órfãs" (traces raiz soltos
criados no mesmo intervalo, sinal do contexto perdido), cria links públicos (share) e desenha
`docs/evidencias/langsmith_erro_antes.png` (árvore ANTES × DEPOIS) via Edge headless.

    uv run python scripts/langsmith_erro_evidencia.py
"""
import datetime as dt
import html
import json
import os
import pathlib
import subprocess
import sys

from dotenv import load_dotenv

RAIZ = pathlib.Path(__file__).resolve().parent.parent
load_dotenv(RAIZ / ".env")
from langsmith import Client  # noqa: E402

PASTA = RAIZ / "docs/evidencias/erro_producao"
EDGE = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]
c = Client()


def arvore(run_id: str):
    raiz = c.read_run(run_id)
    runs = list(c.list_runs(trace_id=raiz.trace_id))
    return raiz, runs


def fmt(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def tokens(r):
    return int(r.total_tokens or 0)


def resumo(rotulo: str) -> dict:
    info = json.loads((PASTA / f"langsmith_{rotulo}.json").read_text(encoding="utf-8"))
    traces, todos = [], []
    for etapa, rid in info["run_ids"].items():
        raiz, runs = arvore(rid)
        por_id = {r.id: r for r in runs}
        llms = [r for r in runs if r.run_type == "llm"]
        pais = []
        for l in llms:            # nó do grafo que contém a chamada (primeiro ancestral com nome de nó)
            p, cadeia = por_id.get(l.parent_run_id), []
            while p is not None:
                cadeia.append(p.name)
                p = por_id.get(p.parent_run_id)
            no = next((n for n in cadeia if n.startswith(("avaliador", "roteador", "consenso", "debate", "auditor",
                                                          "devolutiva", "hitl"))), cadeia[0] if cadeia else "?")
            pais.append(no)
        url = c.read_run_shared_link(rid) or c.share_run(rid)
        traces.append({"etapa": etapa, "run_id": rid, "nome": raiz.name, "runs_na_arvore": len(runs),
                       "chamadas_llm": len(llms), "tokens_llm": sum(tokens(l) for l in llms),
                       "nos_com_llm": pais, "link_publico": url})
        todos += runs
    # chamadas órfãs: traces raiz de LLM criados durante a execução, fora da árvore da correção
    ini = dt.datetime.fromtimestamp(info["inicio_epoch"] - 2, dt.timezone.utc)
    fim = dt.datetime.fromtimestamp(info["fim_epoch"] + 5, dt.timezone.utc)
    orf = [r for r in c.list_runs(project_name=info["projeto"], is_root=True, start_time=ini, run_type="llm")
           if r.start_time.replace(tzinfo=dt.timezone.utc) <= fim]
    out = {"rotulo": rotulo, "codigo": info["raiz_codigo"], "redacao": info["redacao"], "traces": traces,
           "chamadas_llm_na_arvore": sum(t["chamadas_llm"] for t in traces),
           "tokens_llm_na_arvore": sum(t["tokens_llm"] for t in traces),
           "chamadas_llm_orfas_mesmo_intervalo": len(orf),
           "tokens_orfaos": sum(tokens(r) for r in orf),
           "orfas_ids": [str(r.id) for r in orf]}
    return out


def lista_nos(t):
    cont = {}
    for n in t["nos_com_llm"]:
        cont[n] = cont.get(n, 0) + 1
    return cont


def painel(r: dict, cor: str, titulo: str) -> str:
    linhas = []
    for t in r["traces"]:
        linhas.append(f"<div class='raiz'>▸ {html.escape(t['nome'])} <span>({t['runs_na_arvore']} runs, "
                      f"{t['chamadas_llm']} LLM, {fmt(t['tokens_llm'])} tokens)</span></div>")
        for no, n in sorted(lista_nos(t).items()):
            linhas.append(f"<div class='no'>└─ {html.escape(no)} → <b>ChatGoogleGenerativeAI [llm]</b> × {n}</div>")
        if not t["nos_com_llm"]:
            linhas.append("<div class='no'>└─ (nenhuma chamada de LLM na árvore)</div>")
    av = sum(1 for t in r["traces"] for n in t["nos_com_llm"] if n.startswith("avaliador"))
    orf = r["chamadas_llm_orfas_mesmo_intervalo"]
    return f"""<div class='painel' style='border-color:{cor}'>
<h2 style='color:{cor}'>{titulo}</h2>
<div class='kpi'><b>{r['chamadas_llm_na_arvore']}</b> chamadas de LLM na árvore · <b>{fmt(r['tokens_llm_na_arvore'])}</b> tokens ·
avaliadores visíveis: <b>{av}/10</b></div>
<div class='kpi'>traces raiz soltos de LLM no mesmo intervalo (fora da árvore): <b>{orf}</b> ({fmt(r['tokens_orfaos'])} tokens)</div>
{''.join(linhas)}
<div class='link'>{html.escape(r['traces'][0]['link_publico'] or '')}</div>
</div>"""


antes, depois = resumo("ANTES-e9be85f"), resumo("DEPOIS-HEAD")
ev = {"descricao": "R23: mesmo caso (R07, Gemini real) no LangSmith, código do commit e9be85f (bug) × HEAD (copy_context)",
      "gerado_em": dt.datetime.now().isoformat(timespec="seconds"), "antes": antes, "depois": depois}
(PASTA / "langsmith_antes_depois.json").write_text(json.dumps(ev, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk not in ("orfas_ids",)} for k, v in
                  (("antes", antes), ("depois", depois))}, indent=1, ensure_ascii=False, default=str)[:4000])

pag = f"""<!doctype html><html><head><meta charset='utf-8'><style>
body {{ font-family: Arial, sans-serif; background:#fff; color:#111; margin:20px; width:1180px; }}
h1 {{ font-size:22px; margin:0 0 4px; }} .sub {{ color:#555; font-size:14px; margin-bottom:16px; }}
.grid {{ display:flex; gap:20px; }} .painel {{ flex:1; border:3px solid; border-radius:10px; padding:14px 18px; }}
h2 {{ margin:0 0 8px; font-size:19px; }} .kpi {{ font-size:15px; margin:4px 0; }}
.raiz {{ font-family:Consolas, monospace; font-size:14px; margin-top:12px; font-weight:bold; }}
.raiz span {{ font-weight:normal; color:#555; }}
.no {{ font-family:Consolas, monospace; font-size:14px; margin-left:22px; line-height:1.55; }}
.link {{ font-family:Consolas, monospace; font-size:11px; color:#2557a7; margin-top:12px; word-break:break-all; }}
</style></head><body>
<h1>R23 · LangSmith (projeto aula-viva): correção da R07 com Gemini, antes × depois</h1>
<div class='sub'>Árvores lidas pela API do LangSmith em {ev['gerado_em']}. ANTES = commit e9be85f (git worktree); DEPOIS = HEAD com copy_context() no watchdog.</div>
<div class='grid'>{painel(antes, '#b42318', 'ANTES (e9be85f): avaliadores fora da árvore')}
{painel(depois, '#067647', 'DEPOIS (HEAD): cada avaliador dentro do seu nó')}</div>
</body></html>"""
tmp = PASTA / "_langsmith_erro.html"
tmp.write_text(pag, encoding="utf-8")
png = RAIZ / "docs/evidencias/langsmith_erro_antes.png"
edge = next(p for p in EDGE if pathlib.Path(p).exists())
altura = 215 + 26 * max(sum(len(lista_nos(t)) + 1 for t in r["traces"]) for r in (antes, depois))
subprocess.run([edge, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size=1220,{altura}",
                f"--screenshot={png}", tmp.as_uri()], check=True, timeout=120)
tmp.unlink()
print("PNG:", png)
