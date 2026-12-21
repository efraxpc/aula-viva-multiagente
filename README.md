# Aula Viva — sistema multiagente de compras escolares guiado pela BNCC (LangGraph)

> **O professor planeja pela BNCC, o Pedro compra o que a BNCC pede, e a coordenação aprova.**

**Vídeo:** [YouTube](https://youtu.be/3PnDJbS8j_g) (cópia no [Google Drive Infnet](https://drive.google.com/file/d/17fbfLo0QxoptTuaiAw8PiMUe05JuatLv/view?usp=sharing)) · **Relatório (PDF):** [`docs/efrain_colmenares_ai-agents_langgraph-multiagent.pdf`](docs/efrain_colmenares_ai-agents_langgraph-multiagent.pdf)

Projeto final da disciplina *Arquiteturas Multiagentes com LangGraph* (Infnet). O domínio é o mesmo do agente anterior, **compras assistidas**, agora na escola: o **Pedro** (bloco *Criação de Agentes Cognitivos com LangChain*) foi reescrito como StateGraph, com os mesmos passos de raciocínio, e virou o subgrafo **Pedro Escolar** (comparação de ofertas em código, RAG de políticas, aprovação da coordenação). O **Copiloto do professor** planeja a aula pela BNCC (+ DUA) e deriva os materiais por habilidade; cada item do catálogo traz os códigos BNCC que atende, e o Pedro sinaliza compra sem vínculo com o plano (política ESC-BNCC-01). O **Corretor ENEM** (avaliadores C1–C5 em paralelo, consenso ponderado, auditor, watchdog e HITL do professor pela regra de discrepância do INEP) é o terceiro especialista. Tudo coordenado por um Agent Router com guardrails para menores/LGPD. **Todas as redações são sintéticas; o catálogo de lojas e as políticas de compras são fictícios.**

## Instalação em 4 passos

**Você precisa de:** Git e o [uv](https://docs.astral.sh/uv/) (o uv instala o Python 3.12 sozinho). Os comandos `./project.sh` são de shell (bash), por isso no Windows use o Git Bash ou o WSL.

| Sistema | Terminal para os comandos | Instalar o uv |
|---|---|---|
| **macOS** | Terminal | `curl -LsSf https://astral.sh/uv/install.sh \| sh` (ou `brew install uv`) |
| **Linux** | qualquer terminal | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| **Windows (opção A, recomendada)** | **Git Bash** (vem com o [Git for Windows](https://git-scm.com/download/win)) | no PowerShell: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 \| iex"` (ou `winget install astral-sh.uv`) e reabra o Git Bash |
| **Windows (opção B)** | **WSL** (Ubuntu): `wsl --install` no PowerShell como administrador | dentro do Ubuntu: `curl -LsSf https://astral.sh/uv/install.sh \| sh` |

Testado no Windows 11 (Git Bash e WSL Ubuntu); os mesmos comandos valem para macOS e Linux.

> **Chave do Gemini:** para ver os agentes com o modelo real é preciso uma chave **própria** da API do Gemini (`GOOGLE_API_KEY`, gratuita para criar em https://aistudio.google.com/apikey; o uso é cobrado na conta de quem cria). **Sem a chave o projeto roda igual em modo demonstração (dummy, offline)**: todos os fluxos, o HITL e os testes funcionam, mas as respostas dos agentes são simuladas.

**1. Baixe o projeto**

```bash
git clone https://github.com/efraxpc/aula-viva-multiagente.git
cd aula-viva-multiagente
```

**2. Instale tudo com um comando**

```bash
./project.sh setup
```

Instala as dependências e cria o arquivo `.env` a partir do `.env.example`.

**3. Configure as chaves**

Abra o arquivo `.env` e preencha:

| Chave | Para que serve | Onde criar |
|---|---|---|
| `GOOGLE_API_KEY` | Liga os agentes (Gemini). Sem ela tudo roda em modo dummy, offline | https://aistudio.google.com/apikey |
| `LANGSMITH_API_KEY` | Tracing e avaliação no LangSmith (opcional) | https://smith.langchain.com (Settings, API Keys) |
| `LANGSMITH_ENDPOINT` | API da região da conta (ex.: `https://aws.api.smith.langchain.com`); sem ele, contas fora da região padrão recebem 403 | URL do painel (`aws.smith…`, `eu.smith…`) |
| `SUPABASE_DB_URL` | Vector store Supabase + PGVector (opcional; sem ela usa o fallback local TF-IDF). Use a string **Session pooler** (botão Connect → Direct → Session pooler), depois `uv run python scripts/indexar_supabase.py`. Evidência do índice real (1.303 habilidades): `docs/evidencias/supabase_pgvector.txt` | https://supabase.com (Connect, Session pooler) |

**Importante:** o projeto não traz nenhuma chave. Quem for rodar (por exemplo, o professor) usa as próprias chaves; o uso da API é cobrado na conta do dono da chave.

**4. Rode a demo**

```bash
./project.sh demo
```

Mostra em streaming o roteador, o Copiloto BNCC, o Corretor ENEM e o Pedro Escolar. Quando a nota for discrepante, o sistema pausa e pede a decisão do professor (aprovar, rejeitar ou editar); quando uma compra passa de R$ 2.000, pausa e pede a aprovação da coordenação.

Só o Pedro Escolar (compra de 8 kits de robótica + plano de robótica → cotação dos materiais):

```bash
./project.sh demo --pedro          # interativo: a coordenação aprova/rejeita no teclado
./project.sh demo --pedro --auto   # sem perguntas
```

## Primeiro teste

```bash
./project.sh test
```

A resposta esperada é `60 passed, 1 skipped` (offline, sem chave; o teste pulado é o de integração com o Supabase, opt-in).

## Interface gráfica

```bash
./project.sh ui                         # abre em http://localhost:8501 (Ctrl+C para sair)
AULA_VIVA_LLM=dummy ./project.sh ui     # mesma interface sem chave
./project.sh ui-start | ui-stop         # em segundo plano (porta: AULA_VIVA_UI_PORT)
```

Interface em Streamlit (`app.py`) para professores e coordenação, sobre o MESMO grafo do terminal e do deploy:

| Aba | O que faz |
|---|---|
| 💬 Assistente | chat roteado pelo supervisor, com a linha do tempo ao vivo dos agentes (`Guardrail → Roteador → Copiloto → Resposta`) via `stream(..., subgraphs=True)`; chips coloridos por camada, nas mesmas cores dos diagramas (guardrails vermelho, roteador âmbar, agentes violeta, ferramentas verde, humano ciano) |
| 📝 Corretor ENEM | gráfico avaliador A × avaliador B × consenso por competência (divergência > 80 em vermelho, regra INEP), total /1000 com faixa, auditor em checklist, devolutiva em cartões por competência, HITL real (aprovar, rejeitar ou editar → `Command(resume=...)`) com registro de quem decidiu e quando |
| 📚 Copiloto do professor | formulário ano/componente/tema/duração → plano com BNCC, DUA e exercícios; botão para cotar os materiais com o Pedro Escolar |
| 🛒 Pedro Escolar | gráfico do total por loja (preço × qtd + frete) com a oferta escolhida em destaque e a linha do orçamento, tabela em R$ e aprovação da coordenação acima de R$ 2.000 |
| 🔎 Bastidores | diagramas nível 1/2/3, linha do tempo vertical da última execução (duração de cada nó, ✓/⏸) com métricas (nós, tempo, chamadas LLM, retries do watchdog, HITL), link do LangSmith e kanban da rubrica |

![Corretor ENEM na interface (Gemini, redação R08 com divergência entre os avaliadores)](docs/evidencias/ui_corretor_v2_gemini.png)

Toda figura da interface traz uma nota curta **"O que significa"** explicando como ler o gráfico.

| Pedro Escolar | Bastidores |
|---|---|
| ![Pedro Escolar](docs/evidencias/ui_pedro_v2.png) | ![Bastidores](docs/evidencias/ui_bastidores_v2_gemini.png) |

No **Copiloto do professor**, os exercícios do plano viram uma *folha de exercícios*: cartões com código BNCC (descrição no tooltip), nível + Bloom, tempo, alternativas A–D, gabarito recolhível e a versão adaptada (DUA) lado a lado. Dois botões exportam DOCX: folha do aluno (sem gabarito) e versão do professor (com gabarito, BNCC e DUA) — exemplos em `docs/evidencias/folha_*_exemplo.docx`.

![Folha de exercícios do Copiloto (Gemini)](docs/evidencias/ui_copiloto_exercicios_zoom_gemini.png)

Telas em `docs/evidencias/ui_*_v2*.png` (geradas com `uv run --with playwright python scripts/capturar_ui.py --local --sufixo _v2`; Gemini: `--gemini --sufixo _v2_gemini --so corretor`).

## Comandos do dia a dia

| Para | Comando |
|---|---|
| Instalar tudo | `./project.sh setup` |
| Demo completa no terminal | `./project.sh demo` |
| Demo sem perguntas e sem chave | `AULA_VIVA_LLM=dummy ./project.sh demo --auto` |
| Retomar a conversa salva (SQLite) | `./project.sh retomar` |
| Subir o servidor (deploy LangGraph Platform: `langgraph dev` é o servidor local da LangGraph API, lê o `langgraph.json`) | `./project.sh start` |
| Ver se está ativo | `./project.sh status` |
| Reiniciar (depois de mudar o código ou o `.env`) | `./project.sh restart` |
| Parar | `./project.sh stop` |
| Usar outra porta | `AULA_VIVA_PORT=8124 ./project.sh start` |
| Subir o servidor em modo demo, sem Gemini (dummy + nó lento) | `./project.sh start-demo` |
| Testar o servidor ponta a ponta (com ele ativo) | `uv run python scripts/cliente_deploy.py` · SDK: `uv run python scripts/cliente_sdk.py` |
| Double-texting no servidor real: reject/enqueue/interrupt/rollback + política própria (com ele ativo) | `uv run python scripts/double_texting_real.py` |
| Interface gráfica | `./project.sh ui` |
| Rodar os testes | `./project.sh test` |
| Avaliação em 3 granularidades | `./project.sh avaliar` (`--langsmith` para enviar) |
| Demo só do Pedro Escolar | `./project.sh demo --pedro` |
| Avaliação do Pedro Escolar (5 pedidos) | `./project.sh avaliar-pedro` (`--langsmith --evidencia`) |

Outros experimentos: `scripts/reproduzir_erro_producao.py` + `scripts/langsmith_erro_evidencia.py` (erro de produção antes/depois no LangSmith), `scripts/benchmark_double_texting.py`, `scripts/experimento_agenttool.py`, `scripts/demo_a2a.py`, `frameworks/adk_avaliador_c1.py` (Google ADK), `scripts/gerar_graficos.py` — todos com `uv run python <arquivo>`.

## Deploy (LangGraph Platform)

O Aula Viva é servido pela **LangGraph Platform** (R18). Tudo abaixo funciona sem chave do Gemini.

| Peça | Onde |
|---|---|
| Configuração do deploy: 4 grafos (`aula_viva`, `copiloto`, `corretor`, `pedro_escolar`) + rotas A2A | `langgraph.json` → `aula_viva/servidor.py` |
| Servidor local da Platform (API + `/docs` OpenAPI) | `./project.sh start` → http://127.0.0.1:2024/docs |
| Mesmo servidor em modo demo (dummy + nó lento 2,5 s) | `./project.sh start-demo` (`langgraph.demo.json`) |
| Cliente oficial `langgraph_sdk` (assistants, threads, runs com stream) | `uv run python scripts/cliente_sdk.py` |
| HITL e Agent Card A2A pela API | `uv run python scripts/cliente_deploy.py` |
| Produção (imagem da LangGraph Platform: API + Postgres + Redis) | `Dockerfile` gerado com `uv run langgraph dockerfile Dockerfile`; ou `uv run langgraph build -t aula-viva-api` / `langgraph up` |

### Double texting (R16)

A estratégia está declarada por caso de uso em `aula_viva/double_texting.py::POLITICA_DOUBLE_TEXTING` e é enviada em todo run do SDK (`**kwargs_run(caso)` → `multitask_strategy`):

| Caso de uso | `multitask_strategy` | Por quê |
|---|---|---|
| Corretor ENEM (thread com HITL) | `reject` | correção em curso/pausada não pode ser atropelada; mesma redação = correção existente (hash) |
| Assistente / Copiloto | `enqueue` | pedido do professor não se perde |
| Professor corrige o próprio pedido | `interrupt` | pedido antigo obsoleto |
| Pedro Escolar, nova cotação | `rollback` | cotação substituída some da thread antes da aprovação |

Demo ao vivo: `./project.sh start-demo` e `uv run python scripts/double_texting_real.py --video` (409 / 2 runs / interrupted / apagado; evidência em `docs/evidencias/double_texting_dummy.json`). A aba 🔎 Bastidores da interface mostra a tabela e roda a demo.

## Documentos
- LangSmith (links públicos, sem login): [experimento do Corretor](https://aws.smith.langchain.com/public/deb2b116-fcaf-4b6c-ab8d-d50b5c6c00cb/d) · [experimentos do Pedro Escolar](https://aws.smith.langchain.com/public/889c1b92-8fac-4332-9b31-3715e462c7de/d) · [trace do Pedro Escolar](https://aws.smith.langchain.com/public/1f1547d3-9175-4db6-8035-cad5178c20fc/r) · erro de produção [antes](https://aws.smith.langchain.com/public/6512d5ce-9738-4bf8-a0a5-0f17a453d5fe/r) / [depois](https://aws.smith.langchain.com/public/1d0c5a0e-aacd-4366-943b-ecd545127664/r)
- Relatório: [`docs/RELATORIO.md`](docs/RELATORIO.md) · PDF: `docs/efrain_colmenares_ai-agents_langgraph-multiagent.pdf`
- Rubrica com evidências: [`docs/RUBRICA.md`](docs/RUBRICA.md) · Roteiro do vídeo: [`docs/ROTEIRO_VIDEO.md`](docs/ROTEIRO_VIDEO.md) · falas: [`docs/ROTEIRO_FALAS.md`](docs/ROTEIRO_FALAS.md)
- Diagramas de arquitetura (macro→micro): [nível 1](docs/diagramas/nivel1_visao_geral.png) · [nível 2](docs/diagramas/nivel2_subgrafos.png) · [nível 3](docs/diagramas/nivel3_fluxo_requisicao.png)
- Erro de produção: [`docs/ERRO_PRODUCAO.md`](docs/ERRO_PRODUCAO.md) · Diário: [`docs/DIARIO.md`](docs/DIARIO.md) · Proposta: [`docs/PROPOSTA.md`](docs/PROPOSTA.md)

## Estrutura
```
aula_viva/   grafo.py (pai) · copiloto.py · corretor.py · pedro_escolar.py · router.py · guardrails.py · estado.py
             a2a.py · double_texting.py · agent_tool.py · observabilidade.py · dados.py · llm.py
             servidor.py + webapp.py (deploy langgraph dev)
avaliacao/   datasets.py · avaliadores.py
data/        bncc_habilidades.json (MEC) · inep_grade.json (INEP 2025) · redacoes_sinteticas.json
             catalogo_escolar.json + politicas_compras_escolares/ (FICTÍCIOS, Pedro Escolar)
frameworks/  adk_avaliador_c1.py (Google ADK)
infra/       supabase_pgvector.sql
docs/        relatório, rubrica, roteiro, figuras/, evidencias/
```

Dados: BNCC e Cartilha INEP são documentos públicos oficiais; as redações são **sintéticas** (nenhum dado real de estudante); lojas, ofertas e políticas de compras do Pedro Escolar são **fictícias**.

## Continuidade com o projeto anterior
O Pedro Escolar reproduz, nó a nó, os passos de raciocínio do agente Pedro ([efraxpc/pedro_asistente_de_compras](https://github.com/efraxpc/pedro_asistente_de_compras)): interpretar → validar → localizar item (ReAct) → CEP → comparar ofertas em código → políticas (RAG) → verificar → explicar. A tabela de mapeamento está em [`docs/RELATORIO.md` §1.1](docs/RELATORIO.md).
