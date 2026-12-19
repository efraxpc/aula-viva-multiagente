# Erro real de produção diagnosticado por tracing e corrigido (R23)

## Sintoma (visto no trace, não no resultado)
A correção da redação R07 em modo real (Gemini) **funcionava** — notas, devolutiva e trajetória corretas —,
mas o trace da execução mostrava apenas **4 runs de LLM** e **1.339 tokens**. Pela arquitetura, uma correção
dispara pelo menos 12 chamadas (roteador + 10 avaliadores C1–C5 × 2 passadas + devolutiva).
Ou seja: os 10 avaliadores estavam **invisíveis** para a observabilidade (LangSmith e tracer local) e o custo
era subnotificado ~9×.

| Evidência | Arquivo | runs LLM | tokens |
|---|---|---|---|
| ANTES (commit `e9be85f`) | `docs/evidencias/erro_producao/ANTES_redacao_R07.jsonl` | 4 | 1.339 |
| DEPOIS (commit seguinte, `fix(observabilidade)`) | `docs/evidencias/erro_producao/DEPOIS_redacao_R07.jsonl` | 12 | 12.376 |

No trace ANTES, as 4 chamadas LLM têm como pais `RunnableSequence` (roteador/debate) e `devolutiva`;
nenhuma pertence a um nó `avaliador` (ver `scripts/gerar_graficos.py` → `docs/figuras/f6_erro_producao.png`).

## Diagnóstico
O **watchdog** (`executar_com_watchdog`, `aula_viva/corretor.py`) executa cada avaliador num
`ThreadPoolExecutor` para poder aplicar timeout. Threads novas **não herdam `contextvars`**; o LangChain /
LangGraph guardam em `contextvars` a configuração do run corrente (callbacks, árvore de runs do LangSmith,
`stream_writer`). Resultado: as chamadas `with_structured_output(...).invoke` dos avaliadores rodavam
"órfãs", sem callbacks → fora do trace e fora da contabilidade de tokens. Era um erro de produção típico de
sistemas multiagente: **cada agente funcionava, mas a transição grafo → thread do watchdog perdia contexto**.

## Correção
`aula_viva/corretor.py` (função `executar_com_watchdog`):
```python
ctx = contextvars.copy_context()
fut = ex.submit(ctx.run, fn, n)      # antes: ex.submit(fn, n)
```
Também filtramos `GraphInterrupt` como "interrupt" (controle de fluxo) e não como erro no tracer local.

## Verificação
Mesmo caso, depois da correção: 12 runs LLM, 12.376 tokens, cada avaliador aparece como filho do seu nó
`avaliador` e os eventos de streaming do watchdog (`get_stream_writer`) passaram a chegar ao `demo.py`.

## Observação sobre o LangSmith
O diagnóstico original foi feito com o tracer local (`aula_viva/observabilidade.py`), porque a chave do LangSmith
voltava 403 (o SDK usava o endpoint padrão, e a conta está na região `aws.api.smith.langchain.com`). Com
`LANGSMITH_ENDPOINT` corrigido, o mesmo caso (R07) foi reexecutado já com a correção: no projeto `aula-viva` cada
nó `avaliador` aparece com sua chamada `ChatGoogleGenerativeAI` aninhada (14 chamadas de LLM, ~12 mil tokens no
trace) — ver `docs/evidencias/langsmith_trace.png`. O `copy_context()` é exatamente o que faz essas chamadas
entrarem na árvore do LangSmith.
