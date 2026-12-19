# Rubrica R1–R29 — status Aula Viva

Legenda: ⬜ planejado · 🟡 parcial · ✅ demonstrado. Detalhes em `PROPOSTA.md` §4.

| # | Requisito | Componente-alvo | Aula | Status | Evidência |
|---|---|---|---|---|---|
| R1 | StateGraph que reproduz o raciocínio do agente LangChain anterior | Grafo pai `AulaVivaState`; seção justificando a troca de domínio e o raciocínio herdado (números em código, LLM interpreta, RAG de normas) — **ver decisão 1** | 1 | ⬜ | — |
| R2 | Persistência com checkpointer + threads | `SqliteSaver`; demo: fechar processo e retomar a mesma thread do professor | 1 | ⬜ | — |
| R3 | Gestão do histórico (trim/filter/merge) | `trim_messages` por tokens + `RemoveMessage` de tool messages antigas | 1 | ⬜ | — |
| R4 | Classificar como LLM Call/Chain/Router e justificar | Seção no relatório: Router no topo, Chain no pipeline de correção, agentes ReAct embaixo | 1 | ⬜ | — |
| R5 | ReAct com `ToolNode` + `tools_condition` | Buscador de habilidades BNCC escrito à mão (sem prebuilt) | 2 | ⬜ | — |
| R6 | Reflexion ou Plan-and-Execute + comparação com ReAct | Copiloto P&E + Reescritor Reflexion; tabela de 10 casos (qualidade, latência, custo) | 2 | ⬜ | — |
| R7 | Supervisor com subgraphs + especialista que compõe resultado | Supervisor → subgrafos Copiloto/Corretor; Corretor compõe relatório final | 3 | ⬜ | — |
| R8 | ≥1 dos 5 workflows | Hierárquico (supervisor → subgrafos) + Reflection (revisor) = Híbrido | 3 | ⬜ | — |
| R9 | Comparar LangGraph × AutoGen/TaskWeaver/OpenAI Agents SDK | Tabela com critérios objetivos (estado, HITL, persistência, observabilidade, paralelismo) LangGraph × OpenAI Agents SDK | 3 | ⬜ | — |
| R10 | Protocolo de cooperação: memória compartilhada vs privada | Estado pai compartilhado; schema privado dos avaliadores (seção 2) | 3 | ⬜ | — |
| R11 | Verificação cruzada/routing supervisionado E2E com evidência de mudança | Auditor revisa notas dos avaliadores; caso "antes/depois" em que a nota C5 muda após auditoria | 3 | ⬜ | — |
| R12 | ≥1 troca A2A (Agent Card, tarefa assíncrona) | Agent Card do Corretor + cliente A2A "plataforma escolar" enviando Task e consultando status | 4 | ⬜ | — |
| R13 | Avaliar por escrito se ACP se aplica | Análise: cobrança por correção com escrow liberado após aceite do professor (oráculo = auditor+HITL); conclusão justificada | 4 | ⬜ | — |
| R14 | Saída estruturada + streaming | `NotaCompetencia`, `PlanoDeAula` (Pydantic); streaming de progresso C1…C5 na UI | 4 | ⬜ | — |
| R15 | HITL interrupt/authorize/resume real | Professor confirma/edita nota em divergência (regra INEP 80/100) | 4–5 | ⬜ | — |
| R16 | Estratégia de double-texting | Mesma redação 2× na mesma thread → **reject** (hash do texto) e reaproveita resultado; pedido diferente → enqueue | 5 | ⬜ | — |
| R17 | Guardrails + autonomia/engano/responsabilização | Guardrails 4 camadas (menores, LGPD, ECA Digital); seção ética com riscos concretos (nota injusta, viés regional, aluno se passando por professor) | 5 | ⬜ | — |
| R18 | Deploy LangServe ou LangGraph Platform | `langgraph.json` + `langgraph dev` (assistants/threads/runs) | 6 | ⬜ | — |
| R19 | Observabilidade LangSmith | `LANGSMITH_TRACING=true`; projeto `aula-viva`; capturas de traces | 6 | ⬜ | — |
| R20 | Supabase + PGVector (se houver RAG) | Tabelas `bncc_habilidades` e `inep_grade` com embeddings; fallback FAISS/in-memory no modo dummy | 6 | ⬜ | — |
| R21 | Dataset + avaliadores multiagente | Dataset LangSmith com ~30 redações Essay-BR (notas C1–C5 conhecidas) + 10 pedidos de plano | 6 | ⬜ | — |
| R22 | Avaliar resposta / passo / trajetória | Resposta: erro absoluto da nota total e por competência (QWK); passo: auditor e roteamento corretos; trajetória: ordem esperada de nós | 6 | ⬜ | — |
| R23 | Tracing em produção + correção de erro real | Achar falha real em trace (ex.: C1 punindo citação), corrigir prompt/ferramenta, captura antes/depois | 6 | ⬜ | — |
| R24 | Nomear o padrão de cada mecanismo | Tabela mecanismo → Router / Supervisor / Consenso / (Blackboard e Contract-Net discutidos e descartados) | 7 | ⬜ | — |
| R25 | Reconstruir ≥1 parte para cumprir o padrão | Supervisor reescrito como Agent Router (intenção estruturada + whitelist de capacidades) | 7 | ⬜ | — |
| R26 | Consenso ponderado em ponto de divergência | Consenso entre 2 passadas por competência + auditor com pesos; debate até tolerância de 40 pts | 7 | ⬜ | — |
| R27 | Auditor (Instruction Fidelity) ou Watchdog + retry | Auditor contra a grade INEP **e** watchdog (`asyncio.wait_for` + retry exponencial) nos avaliadores | 7 | ⬜ | — |
| R28 | Diagnóstico da versão prévia e rediseño hierárquico com AgentTool | v1 monolítica (1 prompt corrige tudo) → v2 hierárquica: cada avaliador exposto como tool (AgentTool) ao coordenador | 3, 7 | ⬜ | — |
| R29 | Comparar 1 componente em 2 frameworks | Avaliador de competência C1 em LangGraph × Google ADK (código, controle, tracing, HITL) | 3, 7 | ⬜ | — |

**Contagem:** ✅ 0 · 🟡 0 · ⬜ 29.
