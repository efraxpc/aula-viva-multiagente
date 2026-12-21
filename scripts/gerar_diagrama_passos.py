"""Gera a sequência passo a passo do diagrama nível 1 para o vídeo (docs/diagramas/video/)."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

RAIZ = Path(__file__).resolve().parents[1]
SRC = RAIZ / "docs/diagramas/nivel1_visao_geral_branco.png"
OUT = RAIZ / "docs/diagramas/video"
AZUL, VERDE_OK, CINZA = (30, 110, 235), (25, 150, 60), (60, 64, 72)

R = {  # caixas exatas no PNG 1920x1130
    "prof": (48, 256, 298, 364),
    "guard": (352, 256, 621, 449),
    "rot": (676, 256, 945, 472),
    "cop": (1000, 256, 1329, 400),
    "mat": (1000, 411, 1329, 473),
    "ped": (1000, 485, 1329, 652),
    "hum": (48, 843, 487, 1009),
}
PASSOS = [
    (["prof"], "Passo 1 · O professor pede"),
    (["guard", "rot"], "Passo 2 · Guardrails e roteador decidem quem atende"),
    (["cop"], "Passo 3 · Copiloto planeja pela BNCC (EF06MA07)"),
    (["mat", "ped"], "Passo 4 · Pedro compra o que a BNCC pede"),
    (["hum"], "Passo 5 · A coordenação aprova acima de R$ 2.000"),
]
BARRA = 120


def fonte(t, bold=True):
    for f in (["segoeuib.ttf", "arialbd.ttf"] if bold else ["segoeui.ttf", "arial.ttf"]):
        try:
            return ImageFont.truetype(f, t)
        except OSError:
            pass
    return ImageFont.load_default()


def badge(d, x, y, n, cor, r=26):
    d.ellipse((x - r, y - r, x + r, y + r), fill=cor, outline="white", width=4)
    d.text((x, y + 1), str(n), font=fonte(int(r * 1.25)), fill="white", anchor="mm")


def quadro(passo):
    base = Image.open(SRC).convert("RGB")
    W, H = base.size
    img = Image.new("RGB", (W, H + BARRA), "white")
    if passo == 0:
        img.paste(base, (0, 0))
        img.save(OUT / "n1_passo0.png", optimize=True)
        return
    visiveis = [k for i in range(passo) for k in PASSOS[i][0]]
    # esmaece tudo e recoloca as áreas ativas/feitas
    fade = Image.blend(base, Image.new("RGB", base.size, "white"), 0.55)
    for k in visiveis:
        fade.paste(base.crop(R[k]), R[k][:2])
    img.paste(fade, (0, 0))
    ativos = PASSOS[passo - 1][0]
    # brilho azul suave
    glow = Image.new("L", img.size, 0)
    gd = ImageDraw.Draw(glow)
    for k in ativos:
        x0, y0, x1, y1 = R[k]
        gd.rounded_rectangle((x0 - 10, y0 - 10, x1 + 10, y1 + 10), 18, outline=255, width=14)
    glow = glow.filter(ImageFilter.GaussianBlur(10))
    img = Image.composite(Image.new("RGB", img.size, AZUL), img, glow.point(lambda v: int(v * 0.55)))
    d = ImageDraw.Draw(img)
    for k in ativos:
        x0, y0, x1, y1 = R[k]
        d.rounded_rectangle((x0 - 6, y0 - 6, x1 + 6, y1 + 6), 14, outline=AZUL, width=6)
    # badges: anteriores pequenos/verdes, atual grande/azul
    for i in range(passo):
        k = PASSOS[i][0][0]
        x1, y0 = R[k][2], R[k][1]
        if i == passo - 1:
            badge(d, x1 - 4, y0 - 4, i + 1, AZUL, 30)
        else:
            badge(d, x1 - 4, y0 - 4, i + 1, VERDE_OK, 20)
    # barra de legenda
    d.rectangle((0, H, W, H + BARRA), fill=(24, 28, 36))
    d.rectangle((0, H, 14, H + BARRA), fill=AZUL)
    d.text((60, H + BARRA // 2), PASSOS[passo - 1][1], font=fonte(52), fill="white", anchor="lm")
    d.text((W - 50, H + BARRA // 2), f"{passo}/5", font=fonte(40, False), fill=(170, 176, 190), anchor="rm")
    img.save(OUT / f"n1_passo{passo}.png", optimize=True)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for p in range(6):
        quadro(p)
        print("ok", p)
