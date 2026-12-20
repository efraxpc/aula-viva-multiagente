"""Captura telas da interface (Playwright) para docs/evidencias/ui_*.png.

    ./project.sh ui-start
    uv run --with playwright python scripts/capturar_ui.py [--sufixo _v2] [--so corretor] [--local|--gemini] [--amostra R08]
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
    ap.add_argument("--amostra", default="", help="id da redação do Corretor (ex.: R08); padrão = o da interface")
    ap.add_argument("--largura", type=int, default=1440, help="largura da janela (ex.: 1920)")
    ap.add_argument("--etapas", default="corretor,copiloto,pedro",
                    help="--so chat: sugestões do Assistente a rodar, na ordem (corretor,copiloto,pedro)")
    a = ap.parse_args()
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": a.largura, "height": 1500})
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
            # o Streamlit rola um container interno: ajusta a altura da janela ao conteúdo para pegar a aba inteira
            alt = page.evaluate("() => { const m = document.querySelector('[data-testid=\"stMain\"]');"
                                " const b = m && m.querySelector('[data-testid=\"stMainBlockContainer\"]');"
                                " return b ? b.scrollHeight + 40 : 1500; }")
            page.set_viewport_size({"width": a.largura, "height": max(1100, min(int(alt), 5200))})
            page.wait_for_timeout(900)
            page.screenshot(path=str(OUT / f"ui_{nome}{a.sufixo}.png"), full_page=True)
            page.set_viewport_size({"width": a.largura, "height": 1500})
            print("ok", nome, alt)

        if a.so in ("", "assistente"):
            page.get_by_role("button", name="Plano de aula BNCC").click()
            esperar(page, 300_000)
            page.wait_for_function("() => !document.body.innerText.includes('Roteando o pedido')", timeout=300_000)
            esperar(page)
            foto("assistente")
        if a.so == "chat":  # respostas do Assistente com componentes (uma foto por agente + a conversa inteira)
            botoes = {"corretor": "Corrigir redação", "copiloto": "Plano de aula BNCC", "pedro": "Cotar kit de robótica",
                      "bncc": "Plano + compra BNCC"}
            for etapa in [e for e in a.etapas.split(",") if e]:
                n_antes = page.locator('[data-testid="stChatMessage"]').count()
                page.get_by_role("button", name=botoes[etapa], exact=True).click()
                if etapa == "pedro":
                    page.get_by_role("button", name="Aprovar compra").wait_for(timeout=300_000)
                    esperar(page, 300_000)
                    page.get_by_role("button", name="Aprovar compra").click()
                page.wait_for_function(f"() => document.querySelectorAll('[data-testid=\"stChatMessage\"]').length >= {n_antes + 2}"
                                       " && !document.body.innerText.includes('Roteando o pedido')"
                                       " && !document.body.innerText.includes('Retomando com sua decisão')", timeout=400_000)
                esperar(page, 300_000)
                ultima = page.locator('[data-testid="stChatMessage"]').last
                ultima.scroll_into_view_if_needed()
                page.wait_for_timeout(600)
                ultima.screenshot(path=str(OUT / f"ui_assistente{a.sufixo}_{etapa}.png"))
                print("ok msg", etapa)
            foto("assistente")
        if a.so in ("", "corretor"):
            aba(page, "📝 Corretor ENEM")
            if a.amostra:
                page.get_by_text("· ", exact=False).locator("xpath=ancestor::div[@data-baseweb='select']").first.click()
                page.get_by_role("option", name=a.amostra, exact=False).first.click()
                page.wait_for_timeout(800)
            page.get_by_role("button", name="Corrigir redação").first.click()
            page.get_by_role("button", name="Aprovar notas").wait_for(timeout=300_000)
            esperar(page, 300_000)
            foto("corretor_hitl")
            page.get_by_role("button", name="Aprovar notas").click()
            page.get_by_text("Devolutiva ao estudante").wait_for(timeout=300_000)
            esperar(page, 300_000)
            aba(page, "📝 Corretor ENEM")
            foto("corretor")
            aba(page, "🔎 Bastidores")   # Bastidores mostra a correção recém-aprovada (×10 avaliadores + HITL)
            foto("bastidores")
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
            page.get_by_role("button", name="Aprovar compra").wait_for(timeout=300_000)
            esperar(page)
            aba(page, "🛒 Pedro Escolar")
            foto("pedro_hitl")
            page.get_by_role("button", name="Aprovar compra").click()
            esperar(page)
            aba(page, "🛒 Pedro Escolar")
            foto("pedro")
        if a.so == "pedro_bncc":  # Copiloto (BNCC) → "Cotar materiais com Pedro Escolar" → aba Pedro com chips BNCC
            aba(page, "📚 Copiloto do professor")
            page.get_by_role("button", name="Gerar plano de aula").click()
            esperar(page, 300_000)
            page.get_by_role("button", name="Cotar materiais com Pedro Escolar").click()
            page.get_by_text("Cotação pronta na aba Pedro Escolar").wait_for(timeout=300_000)
            esperar(page, 300_000)
            aba(page, "🛒 Pedro Escolar")
            foto("pedro_bncc")
        if a.so == "bastidores":
            aba(page, "🔎 Bastidores")
            foto("bastidores")
        b.close()


if __name__ == "__main__":
    main()
