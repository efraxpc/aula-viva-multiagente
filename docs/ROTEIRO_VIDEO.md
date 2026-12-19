# Roteiro do vídeo (≤ 10 min, SÓ EXECUÇÃO) — Aula Viva

> O professor pediu: "o vídeo em si é só execução" (aula 30/11, 00:03:39). Explicações ficam no relatório.
> Gravar com **tela + webcam** (Loom ou OBS), subir no Google Drive Infnet com "qualquer pessoa com o link".

**Preparação (antes de gravar, fora do vídeo)**
```bash
cd C:/Users/efrai/projetos/aula-viva-multiagente
uv sync                       # ambiente
rm -f aula_viva.sqlite        # thread limpa para a cena de persistência
```
Terminal com fonte grande (≥ 16 pt), tema escuro, janela maximizada. Duas abas de terminal.

| # | Tempo | Comando / ação | O que deve aparecer na tela (evidência) | Rubrica |
|---|---|---|---|---|
| 0 | 0:00–0:15 | Mostrar a pasta do projeto e `docs/figuras/f0_grafo_xray.png` aberto por 5 s | grafo pai + subgrafos Copiloto, Corretor e **Pedro Escolar** | R1, R7 |
| 1 | 0:15–2:15 | `uv run python demo.py --cena 1` | `roteador → intenção planejar/plano_de_aula ⇒ delega a 'copiloto'`; `planejador` com passos; `buscador_agente tool_call → buscar_habilidade_bncc(...)` (ReAct/ToolNode); `coletar_habilidades ['EF06MA07',…]`; `adaptador_dua`; `revisor críticas: aprovado`; **resposta composta** com códigos BNCC e adaptações TEA | R1, R5, R6, R7, R8, R14 |
| 2 | 2:15–5:00 | `uv run python demo.py --cena 2` | 10 linhas `✓ avaliador Cx/…` chegando em **streaming**; `⏱ WATCHDOG C3/analitica: timeout` seguido de `recuperado (tentativa 2)`; `⚖ consenso ponderado`; `🔎 auditor: redação contém tentativa de prompt injection`; **✋ CHECKPOINT HUMANO** → digitar `e`, `C1`, `120` (editar) → `↩ resume` → nota final com "Revisado por professor(a): sim" | R11, R14, R15, R17, R26, R27 |
| 3 | 5:00–6:00 | `uv run python demo.py --cena 3` | pedido de e-mail/CPF → `delega a 'bloqueado'`; perfil aluno → `[BLOQUEADO]` + `PII mascarada: ['CPF','EMAIL','ESCOLA','NOME']`; linha "redação como ficaria para o LLM: Meu nome é [NOME]…" | R17, R25 |
| 4 | 6:00–6:50 | **fechar** e abrir novo terminal: `uv run python demo.py --retomar` | histórico da thread `prof-ana-6A` lido do SQLite (`checkpoints persistidos: N`) e novo pedido na mesma thread | R2, R3 |
| 4b | 6:50–7:35 | `uv run python demo.py --pedro --auto` (mostrar só a 1ª parte; a cena 5b pode correr sem comentário) | `roteador ⇒ delega a 'pedro_escolar'`; `validar_pedido itens=[(8,'kits de robótica')] … CEP=01310100`; `buscador_agente tool_call → buscar_itens_catalogo` (ReAct/ToolNode); `consultar_cep São Paulo/SP (real)`; `comparar_ofertas … vence O-ROB-01-L02 (descartes: 3)`; `consultar_politicas ['ESC-ORC-01#…']`; **✋ APROVAÇÃO DA COORDENAÇÃO** R$ 2.677,00 → `↩ resume aprovar`; resposta com lojas descartadas por prazo/estoque/pedido mínimo | R1, R5, R7, R15 |
| 5 | 7:35–8:50 | aba 2: `uv run langgraph dev --no-browser --no-reload` ; aba 1: `uv run python scripts/cliente_deploy.py` | Agent Card A2A em `/.well-known/agent.json`; `assistant`, `thread`, `run`; `run 2 PAUSADO (interrupt)` → `run 3 (resume/editar C1=160)` via API | R12, R15, R18 |
| 6 | 8:50–9:40 | `uv run python scripts/demo_a2a.py` (opcional se sobrar tempo) **ou** `uv run pytest -q` | Task A2A `submitted → working → input-required → working → completed`; ou `30 passed, 1 skipped` | R12, R16 |
| 7 | 9:40–9:55 | Mostrar `docs/figuras/f3_granularidades.png` e `f6_erro_producao.png` por 5 s cada | avaliação em 3 granularidades; erro real antes/depois | R22, R23 |

**Alternativa com a interface gráfica (recomendada; mesmo limite de 10 min)**
Abra `./project.sh ui` antes de gravar e troque as cenas 1, 2 e 4b pelas abas: (1) 💬 Assistente → botão "Plano de aula BNCC" (≈1 min, linha do tempo ao vivo); (2) 📝 Corretor ENEM → amostra R07 → "Corrigir redação" → editar C1 → "Salvar edição e retomar" (≈2 min); (4b) 🛒 Pedro Escolar → "Cotar" → "Aprovar compra" (≈1 min); feche em 🔎 Bastidores (30 s). Mantenha no terminal as cenas 3, 4, 5 e os testes.

**Dicas**
- Se a cena 2 não parar no HITL, ela para mesmo assim: o `demo.py` usa `exigir_revisao=True` (política da escola).
- Se a API do Gemini estiver lenta, use `AULA_VIVA_TIMEOUT_DEMO=15` (o watchdog continua demonstrando o timeout do C3).
- Plano B offline (sem internet): `AULA_VIVA_LLM=dummy uv run python demo.py` — mesmo fluxo com LLM determinístico.
- Cena 4b com Gemini leva ~8 s até o interrupt; em `--auto` a coordenação aprova sozinha. Para gravar a decisão manual, rode sem `--auto` e digite `a`.
- Não ler texto na tela; deixe a execução falar. Total previsto: ~9 min 55 s.
