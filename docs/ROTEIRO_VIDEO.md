# Roteiro do vídeo (≤ 10 min, SÓ EXECUÇÃO) — Aula Viva

> O professor pediu: "o vídeo em si é só execução" (aula 30/11, 00:03:39). Explicações ficam no relatório.
> Gravar com **tela + webcam** (Loom ou OBS); subir no Google Drive Infnet ("qualquer pessoa com o link") **e** no YouTube (não listado) e colar os dois links no comentário do Moodle.
> **Meta: 9 min 20 s** (máx. 9:30; folga para o Gemini lento). Se uma cena estourar, corte a cena 7 (só figuras).

**Preparação (antes de gravar, fora do vídeo)**
```bash
cd C:/Users/efrai/projetos/aula-viva-multiagente
uv sync                                    # ambiente
rm -f aula_viva.sqlite                     # banco limpo
uv run python demo.py --cena 1 --auto      # OBRIGATÓRIO: cria a thread prof-ana-6A no SQLite (a UI usa MemorySaver)
./project.sh ui-start                      # interface em http://localhost:8501 (cena 1)
```
Sem o `demo.py --cena 1 --auto`, a cena 4 mostra "checkpoints persistidos nesta thread: 0" (a UI e as cenas 2/3 usam outras threads). Conferido: `rm -f aula_viva.sqlite` → `--cena 1 --auto` → `--retomar` = 7 checkpoints e o novo turno usa EF06MA07.
Deixe aberta numa aba do navegador a imagem `docs/evidencias/langsmith_erro_antes.png` (ou o link público do trace "depois", RELATORIO Aula 6.5) para a cena 7.
Terminal com fonte grande (≥ 16 pt), tema escuro, janela maximizada. Duas abas de terminal.

| # | Tempo | Comando / ação | O que deve aparecer na tela (evidência) | Rubrica |
|---|---|---|---|---|
| 0 | 0:00–0:30 | Falar a frase e mostrar `docs/diagramas/nivel1_visao_geral_branco.png` | **"O professor planeja pela BNCC, o Pedro compra o que a BNCC pede, e a coordenação aprova."** Mesmo domínio do agente anterior (compras assistidas); o Pedro reescrito como StateGraph; a BNCC liga Copiloto → Pedro; o Corretor ENEM é o 3º agente | R1, R7 |
| 1 | 0:30–2:15 | Interface, aba 💬 Assistente → botão **"Plano + compra BNCC"** (6º ano, frações); depois aba 🛒 Pedro Escolar → "Cotar" (kit de robótica) → **Aprovar compra** | trilha `Guardrail → Roteador → Copiloto → Materiais do plano → Pedro Escolar → Resposta`; plano com `EF06MA07…`; cartão da oferta com o chip **Habilidade do plano EF06MA07**; no pedido direto, ✋ aprovação da coordenação (R$ 2.677,00) com o alerta **ESC-BNCC-01** (pedido sem plano): quem responde pela compra é a coordenação | R1, R5, R7, R10, R14, R15, R17 |
| 2 | 2:15–4:35 | `uv run python demo.py --cena 2` | 10 linhas `✓ avaliador Cx/…` em **streaming** (os especialistas do redesenho hierárquico); `⏱ WATCHDOG C3/analitica: timeout` → `recuperado (tentativa 2)`; `⚖ consenso ponderado`; `🔎 auditor: … prompt injection`; **✋ CHECKPOINT HUMANO** → `e`, `C1`, `120` → `↩ resume` → "Revisado por professor(a): sim" | R11, R14, R15, R17, R26, R27, R28 |
| 3 | 4:35–5:25 | `uv run python demo.py --cena 3` | pedido de e-mail/CPF → `delega a 'bloqueado'`; perfil aluno → `[BLOQUEADO]` + `PII mascarada: ['CPF','EMAIL','ESCOLA','NOME']` | R17, R25 |
| 4 | 5:25–6:10 | **fechar** e abrir novo terminal: `uv run python demo.py --retomar` | histórico da thread `prof-ana-6A` lido do SQLite (`checkpoints persistidos nesta thread: 7`) e novo pedido na mesma thread (EF06MA07) | R2, R3 |
| 5a | 6:10–6:40 | **R18 · LangGraph Platform.** Mostrar `langgraph.json` (4 grafos) ~5 s; aba 2: `./project.sh start-demo`; navegador `http://127.0.0.1:2024/docs`; aba 1: `uv run python scripts/cliente_sdk.py` | `"graphs": aula_viva, copiloto, corretor, pedro_escolar`; `✓ Ativo … Docs …/docs`; página OpenAPI (Assistants / Threads / Thread Runs); `assistants (langgraph.json): [...]`, `thread:`, `run:`, `stream → nó higienizar … responder`, `success` | R18 |
| 5b | 6:40–7:25 | aba 1: `uv run python scripts/cliente_deploy.py` | Agent Card A2A em `/.well-known/agent.json`; `run 2 PAUSADO (interrupt)` → `run 3 (resume/editar C1=160)` via API | R12, R15, R18 |
| 5c | 7:25–7:55 | **R16 · double texting.** Disparar `uv run python scripts/double_texting_real.py --video` (~22 s) e, enquanto roda, mostrar `aula_viva/double_texting.py` na constante `POLITICA_DOUBLE_TEXTING` | `corretor_hitl … reject → HTTP 409`; `assistente … enqueue → run1=success · run2=success`; `copiloto_correcao_rapida … interrupt → run1=interrupted`; `pedro_cotacao … rollback → run1=apagado`; `política do app … 2 runs criados` | R16 |
| 6 | 7:55–8:40 | `uv run pytest -q` | `60 passed, 1 skipped` (inclui `test_double_texting.py` e `test_fluxo_bncc_fracoes_copiloto_pedro_com_alerta_na_aprovacao`) | R1, R21 |
| 7 | 8:40–9:20 | Mostrar `docs/evidencias/langsmith_erro_antes.png` (≤ 15 s), depois `docs/figuras/f3_granularidades.png` (10 s) | trace no LangSmith: ANTES 4 chamadas e 0/10 avaliadores × DEPOIS 14 chamadas e 10/10; avaliação em 3 granularidades | R19, R22, R23 |

**Plano B sem interface (mesmo tempo):** troque a cena 1 por `uv run python demo.py --pedro --auto` (compra direta + fluxo Copiloto → `materiais_do_plano` → Pedro Escolar com os códigos BNCC do plano) e `uv run python scripts/fluxo_bncc_pedro.py`.

**Dicas**
- Se a cena 2 não parar no HITL, ela para mesmo assim: o `demo.py` usa `exigir_revisao=True` (política da escola).
- Se a API do Gemini estiver lenta, use `AULA_VIVA_TIMEOUT_DEMO=15` (o watchdog continua demonstrando o timeout do C3).
- O `double_texting_real.py --video` precisa do servidor subido com `./project.sh start-demo` (modo dummy + nó lento de 2,5 s, `langgraph.demo.json`): funciona sem Gemini e leva ~22 s. Plano B: aba 🔎 Bastidores → tabela "Double texting" com a última evidência (`docs/evidencias/double_texting_dummy.json`).
- Sem internet ou sem cota do Gemini: barra lateral "Local, sem chave" na interface e `AULA_VIVA_LLM=dummy uv run python demo.py` no terminal — mesmo fluxo com LLM determinístico.
- Não ler texto na tela; deixe a execução falar. Total previsto: **9 min 20 s**.
