"""Gera as imagens anotadas do teleprompter (docs/teleprompter/img/slide_XX.png).

Fontes: capturas da interface (storage/tp/ui_*.png, Playwright 1920x1080), saídas reais dos comandos
(storage/tp/c*.txt) renderizadas como terminal via Edge headless, diagrama nível 1, langsmith_erro_antes.png,
f3_granularidades.png, langgraph.json e POLITICA_DOUBLE_TEXTING. Setas/círculos vermelhos com PIL.

    uv run --no-project --with pillow python scripts/gerar_imagens_teleprompter.py
"""
import html
import math
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).resolve().parent.parent
TP = RAIZ / "storage" / "tp"
OUT = RAIZ / "docs" / "teleprompter" / "img"
OUT.mkdir(parents=True, exist_ok=True)
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
VERM = (229, 57, 53)
# uma cor por marca (1 vermelho, 2 azul, 3 verde, 4 laranja, 5 roxo) = mesma cor do trecho da fala (campo hl)
PAL = [(229, 57, 53), (30, 110, 235), (25, 150, 60), (245, 124, 0), (142, 36, 170)]
CINZA = (90, 90, 90)
ROSA = (216, 27, 96)
FONTE = "C:/Windows/Fonts/arialbd.ttf"


def fonte(t):
    return ImageFont.truetype(FONTE, t)


# ------------------------------------------------------------------ desenho
def seta(d, a, b, w=10, cor=VERM):
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    L = 4.2 * w
    base = (b[0] - L * math.cos(ang), b[1] - L * math.sin(ang))
    d.line([a, base], fill=cor, width=w)
    p1 = (b[0] - L * math.cos(ang - 0.45), b[1] - L * math.sin(ang - 0.45))
    p2 = (b[0] - L * math.cos(ang + 0.45), b[1] - L * math.sin(ang + 0.45))
    d.polygon([b, p1, p2], fill=cor)


def rotulo(d, xy, txt, t=46, anchor="lm", cor=VERM):
    d.text(xy, txt, font=fonte(t), fill=cor, stroke_width=max(4, t // 9), stroke_fill="white", anchor=anchor)
    return d.textbbox(xy, txt, font=fonte(t), stroke_width=max(4, t // 9), anchor=anchor)


def selo(d, c, n, r=30, cor=VERM):
    d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=cor, outline="white", width=4)
    d.text(c, str(n), font=fonte(int(r * 1.3)), fill="white", anchor="mm")


def ponto_borda(rect, p):
    """ponto da borda do retângulo mais próximo da direção de p."""
    x0, y0, x1, y1 = rect
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    dx, dy = p[0] - cx, p[1] - cy
    if dx == 0 and dy == 0:
        return cx, cy
    sx = (x1 - x0) / 2 / abs(dx) if dx else 1e9
    sy = (y1 - y0) / 2 / abs(dy) if dy else 1e9
    s = min(sx, sy)
    return cx + dx * s, cy + dy * s


def anotar(img, itens, w=None, inicio=0):
    """itens: dict(rect, label, at=(x,y) posição do rótulo, n=selo, forma='box'|'oval', t=tamanho)."""
    img = img.convert("RGB")
    d = ImageDraw.Draw(img)
    w = w or max(7, img.width // 220)
    for k, it in enumerate(itens):
        n = it.get("n") or (k + 1 + inicio)
        cor = PAL[(n - 1) % len(PAL)]
        x0, y0, x1, y1 = it["rect"]
        pad = it.get("pad", 8)
        r = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
        if it.get("forma") == "oval":
            d.ellipse(r, outline=cor, width=w)
        else:
            d.rounded_rectangle(r, radius=12, outline=cor, width=w)
        if it.get("label"):
            t = it.get("t", max(40, img.width // 34))
            anc = it.get("anchor", "lm")
            bb = rotulo(d, it["at"], it["label"], t, anc, cor)
            # origem da seta: lado do rótulo mais próximo do alvo
            cx, cy = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
            ox = min(max(cx, bb[0]), bb[2])
            oy = min(max(cy, bb[1]), bb[3])
            if bb[0] <= cx <= bb[2]:
                oy = bb[3] + 6 if cy > bb[3] else bb[1] - 6
            elif bb[1] <= cy <= bb[3]:
                ox = bb[2] + 6 if cx > bb[2] else bb[0] - 6
            alvo = ponto_borda(r, (ox, oy))
            if math.dist((ox, oy), alvo) > 30 and not it.get("sem_seta"):
                seta(d, (ox, oy), alvo, w + 2, cor)
            selo(d, (bb[0] - int(t * 0.85), (bb[1] + bb[3]) / 2), n, int(t * 0.7), cor)
        else:
            selo(d, (r[0] - 10, r[1] - 10), n, 34, cor)
    return img


def margem(img, topo=0, baixo=0, esq=0, dir=0, cor="white"):
    novo = Image.new("RGB", (img.width + esq + dir, img.height + topo + baixo), cor)
    novo.paste(img, (esq, topo))
    return novo


def salvar(img, n, largura=1600):
    if img.width > largura:
        img = img.resize((largura, round(img.height * largura / img.width)), Image.LANCZOS)
    img.save(OUT / f"slide_{n:02d}.png", optimize=True)
    print("ok", n, img.size)


# ------------------------------------------------------------------ terminal
LH, TOP, LARG, COLS = 34, 70, 1600, 84


def terminal(nome, linhas, titulo, cols=None):
    cols = cols or COLS
    """renderiza linhas como terminal escuro (Edge headless); devolve (Image, função linha->rect)."""
    linhas = [l if len(l) <= cols else l[: cols - 1] + "…" for l in linhas]
    linhas = linhas + ["", "", ""]
    corpo = "\n".join(html.escape(l) for l in linhas)
    alt = TOP + LH * len(linhas) + 30
    pagina = f"""<html><head><meta charset=utf-8><style>
    html,body{{margin:0;background:#0f1419;width:{LARG}px;height:{alt}px;overflow:hidden}}
    .bar{{height:46px;background:#2b2f36;color:#cfd6df;font:20px Segoe UI;display:flex;align-items:center;padding-left:18px}}
    .bar i{{width:14px;height:14px;border-radius:7px;display:inline-block;margin-right:8px}}
    pre{{margin:0;position:absolute;top:{TOP}px;left:24px;color:#e6edf3;font:23px/{LH}px Consolas,'Segoe UI Emoji',monospace}}
    </style></head><body><div class=bar><i style=background:#ff5f56></i><i style=background:#ffbd2e></i>
    <i style=background:#27c93f></i>&nbsp; {html.escape(titulo)}</div><pre>{corpo}</pre></body></html>"""
    h = TP / f"term_{nome}.html"
    h.write_text(pagina, encoding="utf-8")
    png = TP / f"term_{nome}.png"
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--screenshot={png}",
                    f"--window-size={LARG},{alt}", h.as_uri()], check=True, capture_output=True, timeout=60)
    img = Image.open(png).convert("RGB").crop((0, 0, LARG, alt))

    def rect(i, j=None, x0=None, x1=None):
        j = i if j is None else j
        larg = max(len(linhas[k]) for k in range(i, j + 1))
        return (x0 if x0 is not None else 20, TOP + LH * i - 2,
                x1 if x1 is not None else min(30 + int(larg * 12.7), LARG - 520), TOP + LH * (j + 1) + 2)
    return img, rect, linhas


def ler(nome):
    txt = (TP / nome).read_text(encoding="utf-8", errors="replace")
    txt = re.sub(r"\x1b\[[0-9;]*m", "", txt).replace("  discrepância", "\n     discrepância")
    txt = txt.replace("Digital); PII mascarada", "Digital);\n     PII mascarada")
    return [l.rstrip() for l in txt.splitlines()]


def idx(linhas, s, start=0):
    for k in range(start, len(linhas)):
        if s in linhas[k]:
            return k
    raise KeyError(s)


def trecho(linhas, a, b):
    return linhas[a:b]


DIR = LARG - 500  # coluna dos rótulos à direita


def main():
    # ---------------- câmera (cena 0, slides 1-3)
    for n, txt in [(1, "Olhe para a câmera"), (2, "Olhe para a câmera"), (3, "Câmera")]:
        img = Image.new("RGB", (1600, 900), (250, 248, 240))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((560, 260, 1040, 560), 40, fill=(40, 44, 52))
        d.rectangle((700, 210, 860, 270), fill=(40, 44, 52))
        d.ellipse((690, 300, 910, 520), fill=(90, 100, 115), outline="white", width=10)
        d.ellipse((750, 360, 850, 460), fill=(20, 22, 26))
        rotulo(d, (800, 680), txt.upper(), 90, "mm", ROSA)
        rotulo(d, (800, 790), "nada para apontar na tela — fale olhando a lente", 44, "mm", ROSA)
        seta(d, (800, 640), (800, 575), 14, ROSA)
        salvar(img, n)

    # ---------------- diagrama nível 1
    diag = Image.open(RAIZ / "docs/diagramas/nivel1_visao_geral_branco.png")
    U, COP, PED, HUM = (40, 255, 300, 365), (995, 255, 1330, 400), (995, 485, 1330, 650), (40, 840, 495, 985)
    SUP = (670, 250, 945, 470)
    img = anotar(margem(diag, baixo=110), [
        dict(rect=(350, 240, 1360, 820), label="CENTRO: roteador + agentes", at=(960, 1180), forma="oval", t=60, anchor="mm")])
    salvar(img, 4)
    img = margem(diag, baixo=110)
    img = anotar(img, [
        dict(rect=U, n=1, label="Professor(a)", at=(390, 125), t=52),
        dict(rect=COP, n=2, label="copiloto (plano)", at=(1420, 140), t=52),
        dict(rect=PED, n=3, label="pedro_escolar", at=(1450, 720), t=52, anchor="lm"),
        dict(rect=HUM, n=4, label="Humano (HITL): coordenação aprova", at=(620, 1190), t=52),
    ])
    d = ImageDraw.Draw(img)
    seta(d, (305, 300), (985, 300), 9, CINZA)        # 1 → 2
    seta(d, (1160, 405), (1160, 478), 9, CINZA)      # 2 → 3
    seta(d, (990, 640), (500, 850), 9, CINZA)        # 3 → 4
    salvar(img, 5)
    img = anotar(margem(diag, baixo=110), [dict(rect=PED, label="pedro_escolar = meu agente anterior, agora grafo", at=(960, 1185),
                             t=50, anchor="mm")])
    salvar(img, 6)

    # ---------------- UI (cena 1) — recorte da área útil 560..1660
    def ui(nome, y0=170, y1=1080):
        return Image.open(TP / f"ui_{nome}.png").convert("RGB").crop((560, y0, 1660, y1))

    def r(x0, y0, x1, y1, oy=170):
        return (x0 - 560, y0 - oy, x1 - 560, y1 - oy)

    img = margem(ui("c1_trilha", 170, 1000), dir=500, cor=(250, 248, 240))
    img = anotar(img, [
        dict(rect=r(588, 212, 676, 244), n=1, label="aba Assistente", at=(1180, 60)),
        dict(rect=r(848, 330, 1094, 366), n=2, label="clique aqui", at=(1180, 220)),
        dict(rect=r(640, 462, 1336, 494), n=3, label="trilha colorida", at=(1180, 400)),
    ])
    salvar(img, 7)
    img = margem(ui("c1_chip", 0, 640), dir=500, cor=(250, 248, 240))
    img = anotar(img, [
        dict(rect=r(784, 528, 850, 552, 0), n=1, label="EF06MA07", at=(1180, 450)),
        dict(rect=r(658, 528, 780, 552, 0), n=2, label="Habilidade do plano", at=(600, 620), anchor="lm"),
        dict(rect=r(638, 392, 900, 416, 0), n=3, label="~R$ 468: SEM aprovação", at=(1000, 300)),
    ])
    salvar(img, 8)
    img = margem(ui("c1_aprov", 170, 800), dir=500, cor=(250, 248, 240))
    img = anotar(img, [
        dict(rect=r(972, 210, 1080, 244), n=1, label="MUDE p/ Pedro Escolar", at=(1120, 40), t=40),
        dict(rect=r(602, 440, 682, 478), n=2, label="Cotar", at=(820, 330)),
        dict(rect=r(588, 516, 1616, 590), n=3, label="aprovação ~R$ 2.677", at=(1180, 430), t=40),
    ])
    salvar(img, 9)
    img = margem(ui("c1_aprov", 170, 860), dir=500, cor=(250, 248, 240))
    img = anotar(img, [
        dict(rect=r(588, 708, 732, 748), n=1, label="Aprovar compra", at=(700, 650)),
        dict(rect=r(588, 650, 1616, 690), n=2, label="alerta ESC-BNCC-01", at=(1140, 400)),
    ])
    salvar(img, 10)

    # ---------------- cena 2 (terminal real, demo.py --cena 2)
    c2 = ler("c2.txt")
    a = idx(c2, "CENA 2") - 1
    T = "uv run python demo.py --cena 2"
    ex = trecho(c2, a, idx(c2, "› auditor") + 1)
    img, R, L = terminal("c2a", ex, T)
    i1, i9 = idx(L, "✓ avaliador"), idx(L, "C5/holistica")
    salvar(anotar(img, [dict(rect=R(i1, i9), label="avaliadores", at=(DIR, TOP + LH * i1 - 40))]), 11)
    ia, ib = idx(L, "C1/analitica"), idx(L, "C1/holistica")
    salvar(anotar(img, [dict(rect=R(i1, i9), label="C1..C5", at=(DIR, TOP + LH * (i1 + 2))),
                        dict(rect=R(ia, ia), label="analítica", at=(DIR, TOP + LH * (i9 + 4))),
                        dict(rect=R(ib, ib), label="holística", at=(DIR, TOP + LH * (i9 + 6)))]), 12)
    w = idx(L, "WATCHDOG")
    salvar(anotar(img, [dict(rect=R(w, w + 1), label="WATCHDOG", at=(DIR, TOP + LH * (w - 4))),
                        ]), 13)
    cp, au = idx(L, "⚖"), idx(L, "auditor: redação")
    salvar(anotar(img, [dict(rect=R(cp, cp, x1=560), n=1, label="consenso", at=(DIR, TOP + LH * (cp - 5))),
                        dict(rect=R(au, au), n=2, label="auditor: injection", at=(DIR - 40, TOP + LH * (au + 4)), t=40)]), 14)
    salvar(anotar(img, [dict(rect=R(cp + 1, cp + 1), label="discrepância INEP (varia)",
                             at=(DIR - 120, TOP + LH * (cp - 5)), t=44)]), 15)
    ex2 = trecho(c2, idx(c2, "› consenso"), idx(c2, "› hitl") + 1)
    img, R, L = terminal("c2b", ex2, T)
    po, ck = idx(L, "auditor: política"), idx(L, "CHECKPOINT HUMANO")
    salvar(anotar(img, [dict(rect=R(po, po), n=1, label="auditor: política", at=(DIR, TOP + LH * (po + 3))),
                        dict(rect=R(ck, ck, x1=1560), n=2, label="CHECKPOINT HUMANO", at=(DIR - 100, TOP + LH * (ck + 6)), t=48)]), 16)
    ex3 = trecho(c2, idx(c2, "notas propostas"), idx(c2, "Devolutiva por competência"))
    ex3 = [l.replace("    competência", "\n   competência").replace("    nova nota", "\n   nova nota").replace("    ↩", "\n   ↩")
           for l in ex3]
    ex3 = "\n".join(ex3).splitlines()
    img, R, L = terminal("c2c", ex3, T)
    pe = idx(L, "[a]provar")
    rv = idx(L, "Revisado por")
    salvar(anotar(img, [dict(rect=R(pe, pe + 2), n=1, label="digite e → C1 → 120", at=(DIR - 40, TOP + LH * (pe - 3)), t=40),
                        dict(rect=R(rv, rv), n=2, label="Revisado: sim", at=(DIR, TOP + LH * (rv + 1)))]), 17)

    # ---------------- cena 3
    c3 = ler("c3.txt")
    ex = trecho(c3, idx(c3, "CENA 3") - 1, idx(c3, "redação como ficaria") + 1)
    img, R, L = terminal("c3", ex, "uv run python demo.py --cena 3")
    db, bl = idx(L, "delega a 'bloqueado'"), idx(L, "[BLOQUEADO]")
    salvar(anotar(img, [dict(rect=R(db, db), n=1, label="delega a bloqueado", at=(DIR, TOP + LH * (db - 3)), t=42),
                        dict(rect=R(bl, bl, x1=1570), n=2, label="[BLOQUEADO]", at=(DIR, TOP + LH * (bl + 4)))]), 18)
    rd = idx(L, "redação como ficaria")
    salvar(anotar(img, [dict(rect=R(bl, bl, x1=1570), n=1, label="PII mascarada", at=(120, TOP + LH * (len(L) - 1)), t=46),
                        dict(rect=R(rd, rd, x1=1570), n=2, label="LLM só vê [NOME] [CPF]", at=(800, TOP + LH * (len(L) - 1)), t=44)]), 19)

    # ---------------- cena 4
    c4 = ler("c4.txt")
    ex = trecho(c4, idx(c4, "CENA 4") - 1, idx(c4, "› planejador") + 1)
    img, R, L = terminal("c4", ex, "uv run python demo.py --retomar   (terminal NOVO)")
    k = idx(L, "checkpoints persistidos")
    salvar(anotar(img, [dict(rect=R(k, k), label="checkpoints: 7 (SQLite)", at=(DIR - 60, TOP + LH * (k + 4)), t=44)]), 20)

    # ---------------- cena 5a: langgraph.json + /docs
    js = (RAIZ / "langgraph.json").read_text(encoding="utf-8").splitlines()
    img, R, L = terminal("lgjson", js, "langgraph.json (editor)")
    g0, g1 = idx(L, '"graphs"'), idx(L, '"pedro_escolar"')
    a1 = anotar(img, [dict(rect=R(g0, g1 + 1), n=1, label="4 grafos publicados", at=(DIR - 40, TOP + LH * (g0 + 1)), t=42)])
    docs = Image.open(TP / "docs_api.png").convert("RGB")
    docs = anotar(docs, [dict(rect=(350, 150, 820, 190), n=2, label="navegador /docs", at=(900, 470), t=56),
                         dict(rect=(960, 225, 1520, 260), label="127.0.0.1:2024", at=(1000, 640), t=48)], inicio=1)
    docs = docs.resize((1600, 900))
    comp = Image.new("RGB", (1600, a1.height + 900 + 10), "white")
    comp.paste(a1, (0, 0)); comp.paste(docs, (0, a1.height + 10))
    salvar(comp, 21)
    c5a = ler("c5a.txt")
    img, R, L = terminal("c5a", c5a, "aba 1: uv run python scripts/cliente_sdk.py")
    s0, s1, su = idx(L, "stream → nó"), idx(L, "nó responder"), idx(L, "'success'")
    salvar(anotar(img, [dict(rect=R(s0, s1), n=1, label="stream → nó", at=(DIR, TOP + LH * s0)),
                        dict(rect=R(su, su), n=2, label="success", at=(DIR, TOP + LH * (su + 2)))]), 22)

    # ---------------- cena 5b
    c5b = ler("c5b.txt")
    img, R, L = terminal("c5b", c5b, "aba 1: uv run python scripts/cliente_deploy.py")
    ag = idx(L, "A2A Agent Card")
    salvar(anotar(img, [dict(rect=R(ag, ag), label="Agent Card A2A", at=(DIR, TOP + LH * (ag + 5)), t=46),
                        ]), 23)
    p2, p3 = idx(L, "run 2 PAUSADO"), idx(L, "run 3")
    salvar(anotar(img, [dict(rect=R(p2, p2, x1=1560), n=1, label="run 2 PAUSADO (HITL)", at=(110, TOP + LH * (len(L) - 1)), t=44),
                        dict(rect=R(p3, p3, x1=1560), n=2, label="run 3 = resume", at=(900, TOP + LH * (len(L) - 1)), t=44)]), 24)

    # ---------------- cena 5c
    src = (RAIZ / "aula_viva/double_texting.py").read_text(encoding="utf-8").splitlines()
    i0 = idx(src, "POLITICA_DOUBLE_TEXTING: dict")
    ex = src[i0: i0 + 17]
    img, R, L = terminal("dtpy", ex, "aula_viva/double_texting.py (editor)", cols=120)
    itens = [dict(rect=R(0, 0, x1=640), label="POLITICA_DOUBLE_TEXTING", at=(700, TOP - 2), t=40)]
    for n, palavra in enumerate(['"reject"', '"enqueue"', '"interrupt"', '"rollback"'], 2):
        k = next(j for j, l in enumerate(L) if palavra in l and j > 0)
        x = L[k].index(palavra)
        itens.append(dict(rect=(24 + int(x * 12.7) - 4, TOP + LH * k - 2, 24 + int((x + len(palavra)) * 12.7) + 4,
                                TOP + LH * (k + 1) + 2), n=n, pad=4))
    salvar(anotar(img, itens), 25)
    c5c = ler("c5c.txt")
    img, R, L = terminal("c5c", [l.replace("multitask_strategy=", "") for l in c5c],
                         "uv run python scripts/double_texting_real.py --video")
    itens = []
    for n, (palavra, lab) in enumerate([("HTTP 409", "409"), ("enqueue", "enqueue"), ("interrupted", "interrupted"),
                                        ("apagado", "apagado")], 1):
        k = next(j for j, l in enumerate(L) if palavra in l)
        x = L[k].index(palavra)
        itens.append(dict(rect=(24 + int(x * 12.7) - 4, TOP + LH * k, 24 + int((x + len(palavra)) * 12.7) + 4,
                                TOP + LH * (k + 1)), n=n, pad=4))
    img = margem(img, baixo=120, cor=(15, 20, 25))
    d = ImageDraw.Draw(img)
    rotulo(d, (40, img.height - 60), "1 409 → 2 enqueue → 3 interrupted → 4 apagado", 48)
    salvar(anotar(img, itens), 26)

    # ---------------- cena 6
    c6 = ler("c6.txt")
    img, R, L = terminal("c6", c6 + ["", "$"], "uv run pytest -q")
    k = idx(L, "passed")
    salvar(anotar(img, [dict(rect=R(k, k), label="60 passed", at=(DIR, TOP + LH * (k + 2)), t=56)]), 27)

    # ---------------- cena 7
    ls = margem(Image.open(RAIZ / "docs/evidencias/langsmith_erro_antes.png"), topo=0, baixo=170)
    ANT, DEP, LNK = (22, 82, 598, 352), (622, 82, 1198, 352), (636, 320, 1124, 338)
    salvar(anotar(ls, [dict(rect=(10, 10, 1210, 360), label="abra langsmith_erro_antes.png", at=(610, 470), t=50,
                            anchor="mm")], w=8), 28)
    salvar(anotar(ls, [dict(rect=ANT, label="ANTES: 0/10 avaliadores", at=(60, 470), t=50)], w=8), 29)
    salvar(anotar(ls, [dict(rect=DEP, label="DEPOIS: 10/10", at=(650, 470), t=50)], w=8), 30)
    salvar(anotar(ls, [dict(rect=LNK, label="clique: abre avaliador × 10", at=(380, 470), t=46, pad=4)], w=8), 31)
    f3 = margem(Image.open(RAIZ / "docs/figuras/f3_granularidades.png"), baixo=150)
    salvar(anotar(f3, [dict(rect=(10, 10, f3.width - 10, 646), label="f3 · depois OLHE a câmera: Obrigado",
                            at=(f3.width // 2, 730), t=46, anchor="mm")], w=8), 32)


if __name__ == "__main__":
    main()
