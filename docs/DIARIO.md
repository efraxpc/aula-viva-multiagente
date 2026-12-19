# Diário de desenvolvimento — Aula Viva

Cada entrada = uma iteração com commit. Datas em 19/12/2026 (sábado).

| Commit | Iteração | O que foi feito | Achados |
|---|---|---|---|
| `d43f0d9` | 0 — proposta | PROPOSTA, RUBRICA (R1–R29 planejados), arquitetura | — |
| `e9be85f` | 1–3 — base | Grafo pai + estado + SqliteSaver + trim/RemoveMessage; Agent Router; subgrafo Copiloto (P&E + ReAct ToolNode + Reflexion); subgrafo Corretor (Send ×10, consenso, auditor, HITL, watchdog); BNCC extraída do PDF oficial (1.303 habilidades); grade INEP; 10 redações sintéticas | Regex de PII com `(?i)` mascarava "aluno com TDAH" (falso positivo) → corrigido; "corrija" não casava "corrig" no dummy |
| fix observabilidade | 6 — erro real | Tracer local JSONL; trace da R07 mostrou 4 chamadas LLM em vez de 12 → `copy_context()` no watchdog | **Erro real de produção** (`docs/ERRO_PRODUCAO.md`) |
| feat A2A… | 4–5, 7 | A2A (Agent Card, Task assíncrona, input-required), double-texting, AgentTool v1/v2, `langgraph.json` + `langgraph dev` + cliente HTTP (assistants/threads/runs, HITL via API) | O servidor com reload não recarregou o estado novo; usar `--no-reload` na demo |
| feat demo/avaliação | 6–7 | `demo.py` (streaming, HITL interativo, watchdog com falha injetada), avaliação em 3 granularidades, Google ADK (C1 + AgentTool nativo), 18 testes | LLM-as-judge saturou (5/5); monolito com modelo forte errou menos que hierárquico com modelo leve |
| docs figuras | — | 8 figuras geradas das evidências; SQL Supabase/PGVector + indexador | — |
| fix consenso | 7 — R26 | Debate livre inflava notas (6/9 debates subiram para a nota mais alta; viés +24…+32) → ajuste ponderado (`ConsensusAdjustment` da Aula 7) com pesos calibrados | MAE total 112 → 72; HITL 4/10 → 7/10 |
| docs relatório | 8 | RELATORIO (+PDF), RUBRICA com evidências, ROTEIRO_VIDEO, README | Pendências: LangSmith e Supabase (credenciais) |
| R1 continuidade | 9 | Agente Pedro (bloco anterior) portado como subgrafo `pedro_escolar`: 13 passos → nós, comparação em código, RAG de políticas (Supabase), HITL da coordenação, fluxo Copiloto → Pedro | avaliação real 0,8 → 1,0 ("um projetor" sem quantidade) |

## Decisões
- Gemini (`gemini-3.5-flash` / `-flash-lite`): únicos modelos disponíveis com a chave; `gemini-2.5-*` retornou 404.
- Redações sintéticas em vez de Essay-BR: evita qualquer dado de menor e dúvida de licença da versão estendida.
- Subgrafos adicionados como nós (não wrapper) para que `interrupt()` dentro do Corretor funcione com o checkpointer do pai e a memória privada seja garantida pelo schema.
- Pedro Escolar com catálogo e políticas fictícios de compras escolares: mantém um único sistema educacional e permite o fluxo plano de aula → cotação dos materiais.
- Google ADK em venv separado (`frameworks/.venv-adk`) para não conflitar dependências.
