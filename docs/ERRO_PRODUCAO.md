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

## Onde foi diagnosticado e a reprodução no LangSmith
O diagnóstico original (19/12) foi feito com o tracer local (`aula_viva/observabilidade.py`), porque a chave do
LangSmith voltava 403 (o SDK usava o endpoint padrão, e a conta está na região `aws.api.smith.langchain.com`).

Com `LANGSMITH_ENDPOINT` corrigido, o "antes" foi reproduzido no LangSmith com o código que tinha o erro:

```bash
git worktree add ../_wt_aula_viva_e9be85f e9be85f && cp .env ../_wt_aula_viva_e9be85f/
uv run python scripts/reproduzir_erro_producao.py --raiz ../_wt_aula_viva_e9be85f --rotulo ANTES-e9be85f
uv run python scripts/reproduzir_erro_producao.py --raiz . --rotulo DEPOIS-HEAD
uv run python scripts/langsmith_erro_evidencia.py      # lê as árvores pela API, links públicos e PNG
```

| Trace no LangSmith (projeto `aula-viva`, R07, Gemini) | LLM na árvore | avaliadores visíveis | tokens | link público |
|---|---|---|---|---|
| ANTES (commit `e9be85f`) | 4 (roteador, 2× consenso, devolutiva) | 0/10 | 1.319 | https://aws.smith.langchain.com/public/6512d5ce-9738-4bf8-a0a5-0f17a453d5fe/r |
| DEPOIS (HEAD) | 14 (roteador, 10 avaliadores, 2× consenso, devolutiva) | 10/10 | 12.770 | https://aws.smith.langchain.com/public/1d0c5a0e-aacd-4366-943b-ecd545127664/r |

Imagem: `docs/evidencias/langsmith_erro_antes.png`; dados: `docs/evidencias/erro_producao/langsmith_antes_depois.json`.

**12 × 14 chamadas.** O mínimo é 12 (roteador + 10 avaliadores + devolutiva). O consenso só chama o LLM quando as
duas passadas de uma competência divergem mais de 40 pontos (uma chamada por passada). No DEPOIS do tracer local
nenhuma competência foi a ajuste (12); no DEPOIS do LangSmith uma foi (14). A captura antiga
`docs/evidencias/langsmith_trace.png` (já com a correção) também tinha 14 pelo mesmo motivo.
