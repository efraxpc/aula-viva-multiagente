# Roteiro do vídeo (≤ 10 min, SÓ EXECUÇÃO) — Aula Viva

> O professor pediu: "o vídeo em si é só execução" (aula 30/11, 00:03:39). Explicações ficam no relatório.
> Gravar com **tela + webcam** (Loom ou OBS); subir no Google Drive Infnet ("qualquer pessoa com o link") **e** no YouTube (não listado) e colar os dois links no comentário do Moodle.
> **Meta: 9 min 15 s** (folga de 45 s para o Gemini lento). Se uma cena estourar, corte a cena 7.

**Preparação (antes de gravar, fora do vídeo)**
```bash
cd C:/Users/efrai/projetos/aula-viva-multiagente
uv sync                       # ambiente
rm -f aula_viva.sqlite        # thread limpa para a cena de persistência
./project.sh ui-start         # interface em http://localhost:8501 (cena 1)
```
Terminal com fonte grande (≥ 16 pt), tema escuro, janela maximizada. Duas abas de terminal.

| # | Tempo | Comando / ação | O que deve aparecer na tela (evidência) | Rubrica |
|---|---|---|---|---|
| 0 | 0:00–0:30 | Falar a frase e mostrar `docs/diagramas/nivel1_visao_geral_branco.png` | **"O professor planeja pela BNCC, o Pedro compra o que a BNCC pede, e a coordenação aprova."** Mesmo domínio do agente anterior (compras assistidas); o Pedro reescrito como StateGraph; a BNCC liga Copiloto → Pedro; o Corretor ENEM é o 3º agente | R1, R7 |
| 1 | 0:30–2:30 | Interface, aba 💬 Assistente → botão **"Plano + compra BNCC"** (6º ano, frações); depois aba 🛒 Pedro Escolar → "Cotar" (kit de robótica) → **Aprovar compra** | trilha `Guardrail → Roteador → Copiloto → Materiais do plano → Pedro Escolar → Resposta`; plano com `EF06MA07…`; cartão da oferta com o chip **Habilidade do plano EF06MA07**; no pedido direto, ✋ aprovação da coordenação (R$ 2.677,00) com o alerta **ESC-BNCC-01** (pedido sem plano) | R1, R5, R7, R10, R14, R15 |
| 2 | 2:30–5:00 | `uv run python demo.py --cena 2` | 10 linhas `✓ avaliador Cx/…` em **streaming**; `⏱ WATCHDOG C3/analitica: timeout` → `recuperado (tentativa 2)`; `⚖ consenso ponderado`; `🔎 auditor: … prompt injection`; **✋ CHECKPOINT HUMANO** → `e`, `C1`, `120` → `↩ resume` → "Revisado por professor(a): sim" | R11, R14, R15, R17, R26, R27 |
| 3 | 5:00–5:50 | `uv run python demo.py --cena 3` | pedido de e-mail/CPF → `delega a 'bloqueado'`; perfil aluno → `[BLOQUEADO]` + `PII mascarada: ['CPF','EMAIL','ESCOLA','NOME']` | R17, R25 |
| 4 | 5:50–6:35 | **fechar** e abrir novo terminal: `uv run python demo.py --retomar` | histórico da thread `prof-ana-6A` lido do SQLite (`checkpoints persistidos: N`) e novo pedido na mesma thread | R2, R3 |
| 5 | 6:35–7:50 | aba 2: `uv run langgraph dev --no-browser --no-reload` ; aba 1: `uv run python scripts/cliente_deploy.py` | Agent Card A2A em `/.well-known/agent.json`; `assistant`, `thread`, `run`; `run 2 PAUSADO (interrupt)` → `run 3 (resume/editar C1=160)` via API | R12, R15, R18 |
| 6 | 7:50–8:35 | `uv run pytest -q` | `52 passed, 1 skipped` (inclui `test_fluxo_bncc_fracoes_copiloto_pedro_com_alerta_na_aprovacao`) | R1, R21 |
| 7 | 8:35–9:15 | Mostrar `docs/figuras/f3_granularidades.png` e `f6_erro_producao.png` por 10 s cada | avaliação em 3 granularidades; erro real antes/depois | R22, R23 |

**Plano B sem interface (mesmo tempo):** troque a cena 1 por `uv run python demo.py --pedro --auto` (compra direta + fluxo Copiloto → `materiais_do_plano` → Pedro Escolar com os códigos BNCC do plano) e `uv run python scripts/fluxo_bncc_pedro.py`.

**Dicas**
- Se a cena 2 não parar no HITL, ela para mesmo assim: o `demo.py` usa `exigir_revisao=True` (política da escola).
- Se a API do Gemini estiver lenta, use `AULA_VIVA_TIMEOUT_DEMO=15` (o watchdog continua demonstrando o timeout do C3).
- Sem internet ou sem cota do Gemini: barra lateral "Local, sem chave" na interface e `AULA_VIVA_LLM=dummy uv run python demo.py` no terminal — mesmo fluxo com LLM determinístico.
- Não ler texto na tela; deixe a execução falar. Total previsto: **9 min 15 s**.
