"""Captura telas da interface (Playwright) para docs/evidencias/ui_*.png.

    ./project.sh ui-start
    uv run --with playwright python scripts/capturar_ui.py [--sufixo _gemini] [--so corretor]
(primeira vez: uv run --with playwright playwright install chromium)
"""
import argparse
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = f"http://localhost:{os.getenv('AULA_VIVA_UI_PORT', '8501')}"
OUT = Path(__file__).resolve().parent.parent / "docs" / "evidencias"


def esperar(page, ms=120_000):
    page.wait_for_timeout(800)
    page.wait_for_function("() => !document.querySelector('[data-testid=\"stStatusWidget\"]')", timeout=ms)
    page.wait_for_timeout(800)


def aba(page, nome):
    page.get_by_role("tab", name=nome).click()
    page.wait_for_timeout(600)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sufixo", default="")
    ap.add_argument("--so", default="")
    ap.add_argument("--local", action="store_true", help="força o modo local (sem chave) na barra lateral")
    ap.add_argument("--gemini", action="store_true", help="força o modo Gemini (real) na barra lateral")
    a = ap.parse_args()
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1440, "height": 1500})
        page.goto(URL)
        page.wait_for_selector("text=Aula Viva", timeout=60_000)
        esperar(page)
        if a.local and page.get_by_text("Local, sem chave").count():
            page.get_by_text("Local, sem chave").click()
            esperar(page)

        if a.gemini:
            page.get_by_text("Gemini (real)").click()
            esperar(page)

        def foto(nome):
            page.screenshot(path=str(OUT / f"ui_{nome}{a.sufixo}.png"), full_page=True)
            print("ok", nome)

        if a.so in ("", "assistente"):
            page.get_by_role("button", name="Plano de aula BNCC").click()
            esperar(page)
            foto("assistente")
        if a.so in ("", "corretor"):
            aba(page, "📝 Corretor ENEM")
            page.get_by_role("button", name="Corrigir redação").first.click()
            esperar(page, 300_000)
            foto("corretor_hitl")
            page.get_by_role("button", name="Aprovar notas").click()
            esperar(page, 300_000)
            aba(page, "📝 Corretor ENEM")
            foto("corretor")
        if a.so in ("", "copiloto"):
            aba(page, "📚 Copiloto do professor")
            page.get_by_role("button", name="Gerar plano de aula").click()
            esperar(page)
            foto("copiloto")
        if a.so == "exercicios":  # folha de exercícios do Copiloto (cards + DUA + gabarito + downloads)
            page.set_viewport_size({"width": 1440, "height": 3400})
            aba(page, "📚 Copiloto do professor")
            page.get_by_role("button", name="Gerar plano de aula").click()
            esperar(page, 300_000)
            page.get_by_text("Ver gabarito").first.click()
            page.wait_for_timeout(600)
            foto("copiloto_exercicios")
            folha = page.get_by_text("Folha de exercícios").first
            folha.scroll_into_view_if_needed()
            page.set_viewport_size({"width": 1440, "height": 1100})
            folha.evaluate("e => e.scrollIntoView({block: 'start'})")
            page.wait_for_timeout(500)
            page.screenshot(path=str(OUT / f"ui_copiloto_exercicios_zoom{a.sufixo}.png"))
            print("ok exercicios_zoom")
        if a.so in ("", "pedro"):
            aba(page, "🛒 Pedro Escolar")
            page.get_by_role("button", name="Cotar", exact=True).click()
            esperar(page)
            aba(page, "🛒 Pedro Escolar")
            foto("pedro_hitl")
            page.get_by_role("button", name="Aprovar compra").click()
            esperar(page)
            aba(page, "🛒 Pedro Escolar")
            foto("pedro")
        if a.so in ("", "bastidores"):
            aba(page, "🔎 Bastidores")
            foto("bastidores")
        b.close()


if __name__ == "__main__":
    main()
