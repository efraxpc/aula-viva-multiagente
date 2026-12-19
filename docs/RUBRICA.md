# Rubrica R1–R29 — status Aula Viva

Legenda: ⬜ planejado · 🟡 parcial · ✅ demonstrado. Evidência = arquivo:linha (código) + evidência de execução. Relatório: `docs/RELATORIO.md`.

| # | Requisito | Status | Evidência |
|---|---|---|---|
| R1 | StateGraph reproduzindo o raciocínio do agente anterior | ✅ | `aula_viva/grafo.py:102` (construir_grafo), `aula_viva/estado.py:82` (AulaVivaState); continuidade justificada em RELATORIO §1 (risco: domínio novo, aceito pelo professor em 30/11 01:59:03) |
| R2 | Checkpointer + threads entre execuções | ✅ | `grafo.py:125` (SqliteSaver); `docs/evidencias/demo_real_retomar.txt` (novo processo, 7 checkpoints); `tests/test_aula_viva.py::test_r2_persistencia_sqlite_entre_instancias` |
| R3 | Trimming/filtering/merging | ✅ | `grafo.py:37` (trim_messages + RemoveMessage); `copiloto.py:148` (remove msgs do ReAct); `test_r3_trim_remove_mensagens_antigas` |
| R4 | Classificação LLM Call/Chain/Router | ✅ | RELATORIO §2; docstring `grafo.py:1-12` |
| R5 | ReAct com ToolNode + tools_condition | ✅ | `copiloto.py:250` (ToolNode), `copiloto.py:261` (tools_condition); `demo_real_retomar.txt` (5 tool calls reais); `test_r5_react_toolnode_tools_condition` |
| R6 | Reflexion/P&E comparado ao ReAct | ✅ | `copiloto.py:67` (planejador P&E), `copiloto.py:221-236` (revisor Reflexion), `copiloto.py:277` (baseline ReAct); `avaliacao_gemini.json → planos`; `figuras/f5_react_vs_pe.png`; RELATORIO §3.2 |
| R7 | Supervisor com subgraphs compondo resultado | ✅ | `grafo.py:107-108` (subgrafos como nós), `grafo.py:76` (responder compõe); `demo_real_auto.txt` |
| R8 | ≥1 dos 5 workflows | ✅ | híbrido hierárquico + reflexão: `corretor.py:161` (Send fan-out), `copiloto.py:232`; RELATORIO §3.3 |
| R9 | LangGraph × outro orquestrador | ✅ | tabela LangGraph × OpenAI Agents SDK, RELATORIO §3.3 |
| R10 | Memória compartilhada × privada | ✅ | `estado.py:1-11` e schemas `CopilotoState`/`CorretorState`; `test_r8_r10_fanout_e_memoria_privada` |
| R11 | Verificação cruzada com efeito no resultado | ✅ | `corretor.py:216` (debate/consenso), `corretor.py:267` (auditor); 7/10 HITL em `avaliacao_gemini.json`; `test_r11_r27_auditor_muda_resultado` |
| R12 | Troca A2A (Agent Card, Task assíncrona) | ✅ | `aula_viva/a2a.py:45` (AgentCard), `a2a.py:107` (RegistroA2A); `a2a/agent-card-corretor.json`; `docs/evidencias/a2a_task.json`; `/.well-known/agent.json` (`aula_viva/webapp.py`); `test_r12_a2a_task_ciclo_de_estados` |
| R13 | Avaliação escrita do ACP | ✅ | RELATORIO §3.4 (não se aplica hoje; desenho escrow + oráculo HITL para marketplace) |
| R14 | Saída estruturada + streaming | ✅ | `estado.py:33-80` (Pydantic); `corretor.py:42` (get_stream_writer); `demo.py:86` (stream updates+custom, subgraphs) |
| R15 | HITL interrupt/authorize/resume real | ✅ | `corretor.py:322` (interrupt); `demo_real_auto.txt`; `deploy_langgraph_dev.json` (resume via API); `test_r15_hitl_interrupt_authorize_resume` |
| R16 | Estratégia de double-texting | ✅ | `aula_viva/double_texting.py`; `docs/evidencias/double_texting.json`; `figuras/f7_double_texting.png`; `test_r16_double_texting_politica` |
| R17 | Guardrails + autonomia/decepção/responsabilização | ✅ | `aula_viva/guardrails.py`; `grafo.py:136` (kill switch); RELATORIO §3.5 (alto risco estilo AI Act); `test_r17_*` |
| R18 | Deploy LangServe/LangGraph Platform | ✅ | `langgraph.json`, `aula_viva/servidor.py`; `scripts/cliente_deploy.py` → `deploy_langgraph_dev.json` (assistants/threads/runs, `langgraph dev` local) |
| R19 | Observabilidade LangSmith | ✅ | `aula_viva/observabilidade.py:24` (liga tracing no projeto `aula-viva`; `LANGSMITH_ENDPOINT` da região aws) + TracerLocal; 84 traces reais (0% erro) — `docs/evidencias/langsmith_trace.png`, `docs/evidencias/langsmith.txt` |
| R20 | Supabase + PGVector | ✅ | `infra/supabase_pgvector.sql` (vector 0.8.2, HNSW, RLS), `scripts/indexar_supabase.py`, `aula_viva/dados.py:105` (SupabasePGVectorStore, filtro de ano/componente); Supabase real (Postgres 17, Session pooler): **1.303/1.303 habilidades com embedding 768d + 30 descritores INEP**; `docs/evidencias/supabase_pgvector.txt` ("frações equivalentes", 6º, MA → EF06MA07 score 0,738); `tests/test_supabase_integracao.py` (opt-in `AULA_VIVA_TESTE_SUPABASE=1`); fallback TF-IDF só sem `SUPABASE_DB_URL` (testes offline) |
| R21 | Dataset + avaliadores multiagente | ✅ | `avaliacao/datasets.py`, `avaliacao/avaliadores.py`; `scripts/avaliar.py --langsmith` → dataset `aula-viva-corretor` (10 ex.) + experimento `aula-viva-corretor-784880b6` (10/10 runs, 8 métricas) — `docs/evidencias/langsmith_experimento.png` |
| R22 | Resposta / passo / trajetória | ✅ | `avaliacao/avaliadores.py`; `avaliacao_gemini.json`; `figuras/f3_granularidades.png` |
| R23 | Tracing + correção de erro real | ✅ | `docs/ERRO_PRODUCAO.md`; `corretor.py:122` (copy_context); traces ANTES/DEPOIS em `docs/evidencias/erro_producao/`; `figuras/f6_erro_producao.png` (tracer local) + `docs/evidencias/langsmith_trace.png` (pós-correção: LLM de cada avaliador aninhada sob seu nó no LangSmith) |
| R24 | Nomear padrão de cada mecanismo | ✅ | tabela RELATORIO §3.7 |
| R25 | Reconstruir parte para o padrão | ✅ | `router.py:29` (v1 if/else) → `router.py:21,73,78` (Agent Router + whitelist); `figuras/f4_router.png` (65%→100%); `test_r25_*` |
| R26 | Consenso ponderado em divergência real | ✅ | `corretor.py:216`; `data/pesos_consenso.json`; `figuras/f2_consenso.png`, `f9_consenso_v1_v2.png` (MAE total 112→72) |
| R27 | Auditor ou Watchdog + retry | ✅ (ambos) | `corretor.py:267` (auditor), `corretor.py:113` (watchdog); `demo_real_auto.txt` (timeouts reais recuperados); `test_r27_watchdog_retry` |
| R28 | Diagnóstico + redesenho hierárquico com AgentTool | ✅ | `aula_viva/agent_tool.py`; `docs/evidencias/agenttool.json`; `figuras/f8_agenttool_frameworks.png`; `test_r28_agenttool_isola_falha` |
| R29 | 1 componente em 2 frameworks | ✅ | `frameworks/adk_avaliador_c1.py` (Google ADK, AgentTool nativo); `docs/evidencias/adk_c1.json`, `frameworks_c1.json`; RELATORIO §3.7 |

**Contagem:** ✅ 29 · 🟡 0 · ⬜ 0.
