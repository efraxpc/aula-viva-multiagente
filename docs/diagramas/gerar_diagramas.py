"""Gera os 3 diagramas de memorização do Aula Viva, em versão escura e fundo branco (`*_branco`, para impressão
e relatório), HTML + PNG (Edge headless). Nomes de nós = nomes reais do código.
Uso: python docs/diagramas/gerar_diagramas.py [--sem-png]"""
import re
import subprocess
import sys
from pathlib import Path

D = Path(__file__).parent

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{width:1920px;background:#020617;color:#e2e8f0;font-family:'JetBrains Mono',Consolas,monospace;
 background-image:linear-gradient(#1e293b55 1px,transparent 1px),linear-gradient(90deg,#1e293b55 1px,transparent 1px);
 background-size:40px 40px;padding:36px 48px}
h1{font-size:40px;color:#f8fafc}h1 small{font-size:22px;color:#94a3b8;font-weight:400;margin-left:14px}
.mn{margin:14px 0 22px;font-size:24px;color:#fde68a;background:#1e293b;border:1px dashed #fbbf24;border-radius:10px;padding:10px 18px;display:inline-block}
.mn b{color:#fff;font-size:28px}
.box{border:2.5px solid;border-radius:12px;padding:12px 16px;background:#0f172a;position:relative}
.box h3{font-size:22px;margin-bottom:4px}.box p{font-size:17px;color:#cbd5e1;line-height:1.35}
.code{font-size:15px;color:#94a3b8}
.G{border-color:#fb7185;background:#4c0519aa}.G h3{color:#fb7185}
.R{border-color:#fbbf24;background:#451a03aa}.R h3{color:#fbbf24}
.A{border-color:#a78bfa;background:#2e1065aa}.A h3{color:#c4b5fd}
.T{border-color:#34d399;background:#064e3baa}.T h3{color:#34d399}
.H{border-color:#22d3ee;background:#083344aa}.H h3{color:#22d3ee}
.O{border-color:#94a3b8;background:#1e293baa}.O h3{color:#cbd5e1}
.U{border-color:#f8fafc;background:#334155}.U h3{color:#fff}
.arr{font-size:34px;color:#64748b;align-self:center;text-align:center;line-height:1}
.row{display:flex;gap:14px;align-items:stretch}
.col{display:flex;flex-direction:column;gap:12px}
.legend{display:flex;gap:18px;flex-wrap:wrap;margin-top:22px;font-size:17px}
.legend span{display:flex;align-items:center;gap:8px}.legend i{width:22px;height:22px;border-radius:5px;border:2.5px solid;display:inline-block}
.letter{position:absolute;top:-16px;left:-14px;width:34px;height:34px;border-radius:50%;background:#fbbf24;color:#020617;
 font-weight:800;font-size:20px;display:flex;align-items:center;justify-content:center}
.tag{display:inline-block;font-size:14px;border-radius:6px;padding:1px 7px;margin:2px 3px 0 0;background:#0b1220;border:1px solid #475569;color:#e2e8f0}
.priv{border-left:4px solid #f472b6}.shared{border-left:4px solid #38bdf8}
"""

CSS_BRANCO = """
*{box-sizing:border-box;margin:0;padding:0}
body{width:1920px;background:#ffffff;color:#1e293b;font-family:'JetBrains Mono',Consolas,monospace;
 background-image:linear-gradient(#e2e8f033 1px,transparent 1px),linear-gradient(90deg,#e2e8f033 1px,transparent 1px);
 background-size:40px 40px;padding:36px 48px}
h1{font-size:40px;color:#0f172a}h1 small{font-size:22px;color:#475569;font-weight:400;margin-left:14px}
.mn{margin:14px 0 22px;font-size:24px;color:#92400e;background:#fef3c7;border:1px dashed #d97706;border-radius:10px;padding:10px 18px;display:inline-block}
.mn b{color:#0f172a;font-size:28px}
.box{border:2.5px solid;border-radius:12px;padding:12px 16px;background:#ffffff;position:relative}
.box h3{font-size:22px;margin-bottom:4px}.box p{font-size:17px;color:#334155;line-height:1.35}
.code{font-size:15px;color:#475569}
.G{border-color:#e11d48;background:#fff1f2}.G h3{color:#e11d48}
.R{border-color:#d97706;background:#fffbeb}.R h3{color:#d97706}
.A{border-color:#7c3aed;background:#f5f3ff}.A h3{color:#6d28d9}
.T{border-color:#059669;background:#ecfdf5}.T h3{color:#059669}
.H{border-color:#0891b2;background:#ecfeff}.H h3{color:#0891b2}
.O{border-color:#475569;background:#f8fafc}.O h3{color:#334155}
.U{border-color:#0f172a;background:#e2e8f0}.U h3{color:#0f172a}
.arr{font-size:34px;color:#64748b;align-self:center;text-align:center;line-height:1}
.row{display:flex;gap:14px;align-items:stretch}
.col{display:flex;flex-direction:column;gap:12px}
.legend{display:flex;gap:18px;flex-wrap:wrap;margin-top:22px;font-size:17px}
.legend span{display:flex;align-items:center;gap:8px}.legend i{width:22px;height:22px;border-radius:5px;border:2.5px solid;display:inline-block}
.letter{position:absolute;top:-16px;left:-14px;width:34px;height:34px;border-radius:50%;background:#d97706;color:#ffffff;
 font-weight:800;font-size:20px;display:flex;align-items:center;justify-content:center}
.tag{display:inline-block;font-size:14px;border-radius:6px;padding:1px 7px;margin:2px 3px 0 0;background:#f8fafc;border:1px solid #94a3b8;color:#1e293b}
.priv{border-left:4px solid #db2777}.shared{border-left:4px solid #0284c7}
.letter{color:#fff!important}.O{background:#f8fafc!important}.frase{color:#0f172a!important;background:#ecfdf5!important;border-color:#059669!important}
.ponte{color:#065f46!important;background:#ecfdf5!important;border-color:#059669!important}
"""
EXTRA = """
.frase{margin:6px 0 0;font-size:24px;color:#f8fafc;background:#064e3b;border:2px solid #34d399;border-radius:10px;
 padding:8px 16px;display:inline-block}
.ponte{font-size:17px;color:#a7f3d0;background:#064e3baa;border:2px dashed #34d399;border-radius:10px;padding:6px 10px}
"""
CSS += EXTRA
CSS_BRANCO = EXTRA + CSS_BRANCO   # mesma geometria; as cores do branco vêm depois (com !important)
# cores escritas inline no corpo (legenda, notas) → equivalentes para fundo branco
MAPA_BRANCO = {"#064e3b": "#ecfdf5", "#083344": "#ecfeff", "#1e293b": "#f8fafc", "#22d3ee": "#0891b2",
               "#2e1065": "#f5f3ff", "#34d399": "#059669", "#38bdf8": "#0284c7", "#451a03": "#fffbeb",
               "#4c0519": "#fff1f2", "#94a3b8": "#475569", "#a78bfa": "#7c3aed", "#f472b6": "#db2777",
               "#fb7185": "#e11d48", "#fbbf24": "#d97706", "#fde68a": "#92400e"}
ALTURAS = {"nivel1_visao_geral": 1130, "nivel2_subgrafos": 1400, "nivel3_fluxo_requisicao": 1150}

LEGEND = """<div class="legend">
<span><i style="border-color:#fb7185;background:#4c0519"></i>entrada / guardrails</span>
<span><i style="border-color:#fbbf24;background:#451a03"></i>supervisor / roteador</span>
<span><i style="border-color:#a78bfa;background:#2e1065"></i>subgrafos / agentes</span>
<span><i style="border-color:#34d399;background:#064e3b"></i>ferramentas / RAG</span>
<span><i style="border-color:#22d3ee;background:#083344"></i>humano (HITL)</span>
<span><i style="border-color:#94a3b8;background:#1e293b"></i>produção / observabilidade</span></div>"""


def page(title, body, branco=False):
    if branco:
        body = re.sub(r"#[0-9a-fA-F]{6}\b", lambda m: MAPA_BRANCO.get(m.group(0).lower(), m.group(0)), body)
    css = CSS_BRANCO if branco else CSS
    return f"<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'><title>{title}</title><style>{css}</style></head><body>{body}</body></html>"


def b(cls, h, p="", code="", letter=""):
    L = f"<div class='letter'>{letter}</div>" if letter else ""
    c = f"<div class='code'>{code}</div>" if code else ""
    return f"<div class='box {cls}'>{L}<h3>{h}</h3><p>{p}</p>{c}</div>"


# ------------------------------------------------------------------ NÍVEL 1
n1 = f"""
<h1>Nível 1 — Visão geral do Aula Viva <small>compras escolares guiadas pela BNCC · macro: quem fala com quem</small></h1>
<p class="frase">O professor planeja pela BNCC, o Pedro compra o que a BNCC pede, e a coordenação aprova.</p><br>
<div class="mn">Mnemônico <b>E-G-R-A-H-M-O</b> — "<b>E</b>la <b>G</b>uarda <b>R</b>espostas <b>A</b>ntes de <b>H</b>umanos <b>M</b>andarem <b>O</b>k":
Entrada · Guardrails · Roteador · Agentes · Humano · Memória · Observação</div>
<div class="row" style="gap:10px">
 <div class="col" style="width:250px">{b('U','👩‍🏫 Usuário','Professor(a) · Coordenação','')}
   {b('U','Interface','Streamlit <b>app.py</b><br>API <b>langgraph dev</b><br>A2A Agent Card','servidor.py · webapp.py','E')}</div>
 <div class="arr">➜</div>
 <div class="col" style="width:270px">{b('G','Guardrails de entrada','higienizar (trim) → <b>guardrail_entrada</b>: PII mascarada ANTES do 1º LLM · injection · kill switch','grafo.py · guardrails.py','G')}</div>
 <div class="arr">➜</div>
 <div class="col" style="width:270px">{b('R','Supervisor = Agent Router','<b>roteador</b>: LLM extrai Intencao (Pydantic) → CAPABILITY_GRAPH (whitelist) · fora dela → <b>bloqueado</b>','router.py','R')}</div>
 <div class="arr">➜</div>
 <div class="col" style="width:330px">
   {b('A','copiloto','Plano de aula BNCC → materiais por habilidade (P&amp;E + ReAct + Reflexion)','copiloto.py','A')}
   <div class="ponte">⬇ <b>materiais_do_plano</b>: itens + códigos BNCC (EF06MA07…) ⬇</div>
   {b('A','pedro_escolar','Compras assistidas guiadas pela BNCC: o Pedro reescrito como StateGraph · vínculo ESC-BNCC-01','pedro_escolar.py')}
   {b('A','corretor','Redação ENEM: C1..C5 em paralelo + consenso + auditor (3º agente)','corretor.py')}</div>
 <div class="arr">➜</div>
 <div class="col" style="width:250px">{b('G','responder','Compõe a resposta + <b>guardrail_saida</b> (PII residual + aviso de IA)','grafo.py')}
   {b('U','✅ Resposta','streaming ao vivo na UI (updates + custom)')}</div>
</div>
<div class="row" style="margin-top:34px;gap:22px">
 <div style="flex:1">{b('H','🙋 Humano (HITL)','<b>interrupt()</b> → professor aprova/ajusta nota · coordenação aprova compra &gt; R$ 2.000 → <b>Command(resume)</b>','corretor.hitl · pedro_escolar.aprovacao_coordenacao','H')}</div>
 <div style="flex:1">{b('T','💾 Memória','Checkpointer <b>SQLite</b> por <b>thread_id</b>: estado compartilhado + retomar depois','grafo.checkpointer_sqlite','M')}</div>
 <div style="flex:1">{b('T','📚 Conhecimento (RAG)','<b>Supabase pgvector</b>: 1.303 habilidades BNCC · descritores INEP · políticas de compras','dados.py (fallback TF-IDF local)')}</div>
 <div style="flex:1">{b('O','🔭 Observação','<b>LangSmith</b> traces (projeto aula-viva) + TracerLocal JSONL · datasets/avaliadores','observabilidade.py','O')}</div>
</div>
<p style="margin-top:18px;font-size:19px;color:#94a3b8">Faixa de baixo = serviços laterais usados por todos os nós · Arestas fixas START→higienizar→guardrail_entrada→roteador (ordem fixa, Aula 2)</p>
{LEGEND}
"""

# ------------------------------------------------------------------ NÍVEL 2
def chain(items):
    out = []
    for i, it in enumerate(items):
        out.append(it)
        if i < len(items) - 1:
            out.append("<div class='arr' style='font-size:26px'>↓</div>")
    return "<div class='col' style='gap:4px'>" + "".join(out) + "</div>"


cop = chain([
    b('A', '1 · planejador', 'Plan-and-Execute: lista de passos → <b>despachar</b>'),
    b('T', '2 · buscador_agente ⇄ ferramentas', 'ReAct: ToolNode + tools_condition<br>buscar_habilidade_bncc · consultar_codigo_bncc → <b>coletar_habilidades</b>'),
    b('A', '3 · gerador', 'plano + exercícios (Pydantic)'),
    b('A', '4 · adaptador_dua', 'adaptações TEA / TDAH / dislexia'),
    b('A', '5 · revisor 🔁', 'Reflexion: crítica → volta ao <b>gerador</b> (loop) ou segue'),
    b('A', '6 · replanejar → finalizar', 'cada passo volta ao <b>replanejar</b>; sai <b>plano</b>'),
])
cor = chain([
    b('A', '1 · preparar', 'usa a redação já mascarada'),
    b('A', '2 · distribuir → avaliador ×10', '<b>Send</b> fan-out: C1..C5 × (analítica, holística) em paralelo<br>⏱ watchdog: timeout + retry backoff'),
    b('A', '3 · consenso', 'média ponderada (0,565 / 0,435); |A−B|&gt;40 → fator de ajuste'),
    b('R', '4 · auditor', 'regra INEP: &gt;80 numa comp. ou &gt;100 no total = discrepância'),
    b('H', '5 · hitl ✋', '<b>interrupt()</b> → professor decide → resume'),
    b('A', '6 · devolutiva 🔁 → compor', 'feedback com crítica (Reflexion); sai <b>correcao</b>'),
])
ped = chain([
    b('A', '1 · interpretar', 'LLM extrai itens, orçamento, prazo, CEP'),
    b('G', '2 · validar_pedido', 'código confere números · falta algo → <b>esclarecer</b>'),
    b('T', '3 · buscador_agente ⇄ ferramentas', 'ReAct: buscar_itens_catalogo · ver_ofertas → <b>coletar_itens</b>'),
    b('T', '4 · consultar_cep', 'ViaCEP (frete/região)'),
    b('A', '5 · comparar_ofertas → validar_bncc', 'EM CÓDIGO, centavos (não é LLM) · item × habilidade BNCC do plano (ESC-BNCC-01)'),
    b('T', '6 · consultar_politicas → verificar', 'RAG políticas (pgvector) + checagem'),
    b('A', '7 · explicar → aprovacao_coordenacao ✋ → finalizar', '&gt; R$ 2.000 → interrupt; sai <b>compra</b>'),
])

n2 = f"""
<h1>Nível 2 — Por dentro de cada subgrafo <small>micro: os nós reais do código</small></h1>
<div class="mn">Mnemônico: <b>Copiloto P-B-G-D-R</b> (Planeja, Busca, Gera, DUA, Revisa) ·
<b>Corretor P-D-C-A-H-D</b> ("PDCA + Humano + Devolutiva") · <b>Pedro I-V-B-C-C-P-E</b> (Interpreta, Valida, Busca, CEP, Compara, Políticas, Explica)</div>
<div class="row" style="gap:26px">
 <div style="flex:1"><div class="box A" style="padding:14px"><h3 style="font-size:26px">📘 copiloto <span class="code">copiloto.py</span></h3>{cop}
   <p class="code" style="margin-top:8px">Padrão: Plan-and-Execute + ReAct + Reflexion</p></div></div>
 <div style="flex:1"><div class="box A" style="padding:14px"><h3 style="font-size:26px">📝 corretor <span class="code">corretor.py</span></h3>{cor}
   <p class="code" style="margin-top:8px">Padrão: chain fixa + paralelismo (Send) + auditor + HITL</p></div></div>
 <div style="flex:1"><div class="box A" style="padding:14px"><h3 style="font-size:26px">🛒 pedro_escolar <span class="code">pedro_escolar.py</span></h3>{ped}
   <p class="code" style="margin-top:8px">14 nós do Pedro em 7 fases · LLM interpreta/explica, código calcula e confere a BNCC</p></div></div>
</div>
<div class="row" style="margin-top:22px;gap:22px">
 <div class="box O shared" style="flex:1"><h3 style="color:#38bdf8">🔵 Memória COMPARTILHADA (AulaVivaState, no checkpointer)</h3>
  <p><span class="tag">messages</span><span class="tag">pedido</span><span class="tag">intencao</span><span class="tag">destino</span><span class="tag">redacao</span><span class="tag">guardrail</span>
  <span class="tag">plano</span><span class="tag">correcao</span><span class="tag">compra</span><span class="tag">pedido_compra</span><span class="tag">preferencias_compra</span><span class="tag">trajetoria</span></p></div>
 <div class="box O priv" style="flex:1"><h3 style="color:#f472b6">🔒 Memória PRIVADA (só no schema do subgrafo — não volta ao pai)</h3>
  <p>Copiloto: <span class="tag">msgs_react</span><span class="tag">habilidades</span><span class="tag">rascunho</span><span class="tag">criticas</span>
  · Corretor: <span class="tag">avaliacoes</span><span class="tag">consenso</span><span class="tag">discrepancia</span>
  · Pedro: <span class="tag">solicitacao</span><span class="tag">comparacoes</span><span class="tag">politicas</span><span class="tag">alertas_bncc</span></p></div>
</div>
{LEGEND}
"""

# ------------------------------------------------------------------ NÍVEL 3
steps = [
    ("U", "1", "Professor envia", "“Corrija esta redação” + texto, na UI (Streamlit) ou API", "app.py / langgraph dev", "R14·R18", "A4·A6"),
    ("O", "2", "thread_id + checkpoint", "cada nó salva estado no SQLite → dá para pausar e retomar", "checkpointer_sqlite", "R2", "A1"),
    ("G", "3", "higienizar", "trim_messages + RemoveMessage (janela de 1.200 tokens)", "grafo.higienizar", "R3", "A1"),
    ("G", "4", "guardrail_entrada", "ORDEM FIXA: mascara CPF/e-mail/nome → [CPF] antes de qualquer LLM; injection; kill switch", "guardrails.py", "R17", "A2·A5"),
    ("R", "5", "roteador", "Intencao(corrigir, redacao) → CAPABILITY_GRAPH → corretor", "router.py", "R7·R25", "A3·A7"),
    ("A", "6", "distribuir (Send)", "10 avaliadores em paralelo: C1..C5 × analítica/holística, sem verem uns aos outros", "corretor.distribuir", "R8·R10", "A3"),
    ("O", "7", "watchdog", "timeout 45 s → retry com backoff (3×) → fallback degradado", "executar_com_watchdog", "R27·R23", "A7·A6"),
    ("A", "8", "consenso", "nota = Σ(nota·peso)/Σpeso (0,565 / 0,435); se |A−B|>40 → fator de ajuste", "corretor.consenso", "R26·R11", "A7"),
    ("R", "9", "auditor", "regra INEP: diferença >80 numa competência OU >100 no total → discrepância", "corretor.auditor", "R11·R27", "A3·A7"),
    ("H", "10", "hitl: interrupt → resume", "grafo PAUSA; professor aprova/ajusta; Command(resume=…) na mesma thread", "corretor.hitl", "R15", "A4"),
    ("A", "11", "devolutiva → compor", "feedback ao aluno com revisão (Reflexion); sai correcao", "corretor.devolutiva", "R6", "A2"),
    ("G", "12", "responder + guardrail_saida", "remove PII residual + aviso “gerado por IA”", "grafo.responder", "R17", "A5"),
    ("U", "13", "streaming na UI", "linha do tempo ao vivo: stream_mode updates+custom, subgraphs=True", "app.executar", "R14", "A4"),
    ("O", "14", "trace no LangSmith", "árvore de runs por nó (LLM aninhada) → avaliar / depurar", "observabilidade.py", "R19·R21·R23", "A6"),
]
rows = "".join(
    f"<div class='row' style='gap:12px;align-items:center'>"
    f"<div class='letter' style='position:static;width:46px;height:46px;font-size:22px;flex:none'>{n}</div>"
    f"<div class='box {c}' style='flex:1;padding:8px 14px;display:flex;gap:18px;align-items:center'>"
    f"<h3 style='width:330px;flex:none;margin:0'>{t}</h3><p style='flex:1;font-size:18px'>{d}</p>"
    f"<span class='code' style='width:250px;flex:none'>{code}</span>"
    f"<span class='tag' style='font-size:16px;width:150px;text-align:center;flex:none'>{r}</span>"
    f"<span class='tag' style='font-size:16px;width:90px;text-align:center;flex:none;border-color:#fbbf24;color:#fde68a'>{a}</span></div></div>"
    for c, n, t, d, code, r, a in steps)

n3 = f"""
<h1>Nível 3 — Uma requisição ponta a ponta <small>exemplo real: “Corrija esta redação”</small></h1>
<div class="mn">Frase-guia: <b>"Máscara, Rota, Dez, Cão, Média, Juiz, Humano, Saída, Rastro"</b>
(PII · roteador · 10 avaliadores · watchdog · consenso · auditor · HITL · guardrail de saída · LangSmith)</div>
<div class="row" style="gap:12px;margin-bottom:8px;font-size:16px;color:#94a3b8">
 <div style="width:46px"></div><div style="flex:1;display:flex;gap:18px;padding:0 16px">
 <span style="width:330px">nó / mecanismo</span><span style="flex:1">o que acontece</span><span style="width:250px">onde no código</span>
 <span style="width:150px;text-align:center">rubrica</span><span style="width:90px;text-align:center">aula</span></div></div>
<div class="col" style="gap:8px">{rows}</div>
<p style="margin-top:16px;font-size:18px;color:#94a3b8">Sem discrepância (passo 9) → pula o 10 e vai direto à devolutiva. Aulas: A1 StateGraph/memória · A2 ReAct/ordem fixa/Reflexion · A3 Supervisor/workflows ·
A4 A2A/HITL/streaming · A5 guardrails · A6 produção/LangSmith · A7 padrões (router, consenso, watchdog, auditor)</p>
{LEGEND}
"""

EDGE = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]
edge = next((p for p in EDGE if Path(p).exists()), None)
for nome, html, t in [("nivel1_visao_geral", n1, "Nível 1"), ("nivel2_subgrafos", n2, "Nível 2"),
                      ("nivel3_fluxo_requisicao", n3, "Nível 3")]:
    for suf, branco in (("", False), ("_branco", True)):
        arq = D / f"{nome}{suf}.html"
        arq.write_text(page(f"Aula Viva — {t}", html, branco), encoding="utf-8")
        if edge and "--sem-png" not in sys.argv:
            subprocess.run([edge, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size=1920,{ALTURAS[nome]}",
                            f"--screenshot={D / f'{nome}{suf}.png'}", arq.resolve().as_uri()], check=True, timeout=120,
                           capture_output=True)
        print("ok", arq.name)
