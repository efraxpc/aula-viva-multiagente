# Aula Viva — sistema multiagente (LangGraph)

Projeto final da disciplina *Arquiteturas Multiagentes com LangGraph* (Infnet). Copiloto do professor (planos BNCC + DUA) e Corretor de redação ENEM (10 avaliadores C1–C5 em paralelo, consenso ponderado, auditor, watchdog, HITL do professor pela regra de discrepância do INEP), coordenados por um Agent Router com guardrails para menores/LGPD.

## Rodar
```bash
uv sync
uv run pytest -q                       # 18 testes, offline (modo dummy)
uv run python demo.py                  # demo real com streaming e HITL (Gemini; sem chave → dummy)
uv run python demo.py --retomar        # retoma a thread do professor do SQLite (novo processo)
AULA_VIVA_LLM=dummy uv run python demo.py --auto   # sem chave, sem perguntas
```
A chave Gemini é lida de `GOOGLE_API_KEY`/`GEMINI_API_KEY` (ver `.env.example`). Sem chave, tudo roda em modo **dummy** determinístico.

Outros: `scripts/avaliar.py` (3 granularidades), `scripts/benchmark_double_texting.py`, `scripts/experimento_agenttool.py`, `scripts/demo_a2a.py`, `uv run langgraph dev` + `scripts/cliente_deploy.py`, `frameworks/adk_avaliador_c1.py` (Google ADK), `scripts/gerar_graficos.py`.

## Documentos
- Relatório: [`docs/RELATORIO.md`](docs/RELATORIO.md) · PDF: `docs/efrain_colmenares_ai-agents_langgraph-multiagent.pdf`
- Rubrica com evidências: [`docs/RUBRICA.md`](docs/RUBRICA.md) · Roteiro do vídeo: [`docs/ROTEIRO_VIDEO.md`](docs/ROTEIRO_VIDEO.md)
- Erro de produção: [`docs/ERRO_PRODUCAO.md`](docs/ERRO_PRODUCAO.md) · Diário: [`docs/DIARIO.md`](docs/DIARIO.md) · Proposta: [`docs/PROPOSTA.md`](docs/PROPOSTA.md)

## Estrutura
```
aula_viva/   grafo.py (pai) · copiloto.py · corretor.py · router.py · guardrails.py · estado.py
             a2a.py · double_texting.py · agent_tool.py · observabilidade.py · dados.py · llm.py
             servidor.py + webapp.py (deploy langgraph dev)
avaliacao/   datasets.py · avaliadores.py
data/        bncc_habilidades.json (MEC) · inep_grade.json (INEP 2025) · redacoes_sinteticas.json
frameworks/  adk_avaliador_c1.py (Google ADK)
infra/       supabase_pgvector.sql
docs/        relatório, rubrica, roteiro, figuras/, evidencias/
```

Dados: BNCC e Cartilha INEP são documentos públicos oficiais; as redações são **sintéticas** (nenhum dado real de estudante).
