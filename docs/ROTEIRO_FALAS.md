# Roteiro com falas — vídeo Aula Viva (meta 9:30, máx. 9:45)

> Fale pouco e deixe a execução aparecer. Cada fala tem 1 a 3 frases curtas.
> Antes de gravar (fora do vídeo): `rm -f aula_viva.sqlite` · **`uv run python demo.py --cena 1 --auto`** (cria a thread da professora Ana; sem isso a cena 4 mostra 0 checkpoints) · `./project.sh ui-start` · abrir `docs/evidencias/langsmith_erro_antes.png` numa aba · terminal com fonte grande · tela + webcam.

---

## Cena 0 · 0:00–0:55 · Apresentação + abertura (diagrama nível 1)
**Mostrar:** webcam em destaque nos primeiros 5 s → atalho **Diagrama passo a passo** (`docs/diagramas/video/APRESENTAR.html`, clique/→ = próximo passo, F = tela cheia). Fala 4 ("O problema") → passo 0 (diagrama inteiro) · fala 5 → passo 1 em "o professor", passos 2–3 em "planeja pela BNCC", passo 4 em "o Pedro compra", passo 5 em "a coordenação aprova" · fala 6 → ← volta ao passo 4 (Pedro).
**Falar:**
> "Olá, sou o Efrain Guerrero, engenheiro de IA generativa, e este é o meu projeto final da disciplina Arquiteturas Multiagentes com LangGraph, do Infnet.
> A BNCC, Base Nacional Comum Curricular, é o documento oficial que define o que todo aluno do Brasil deve aprender em cada ano. Foi homologada em 2017 para o ensino fundamental e em 2018 para o ensino médio, e é obrigatória em escolas públicas e privadas.
> Por isso planejar pela BNCC é exigência, não opção. Cada habilidade tem um código, como EF06MA07: ensino fundamental, sexto ano, matemática, habilidade sete.
> O problema: o professor perde horas planejando aulas pela BNCC e corrigindo redações, e a escola compra material sem ligação com o que é ensinado.
> O Aula Viva resolve isso com um sistema multiagente: o professor planeja pela BNCC, o Pedro compra o que a BNCC pede, e a coordenação aprova.
> O Pedro é o mesmo agente de compras do bloco anterior, agora reescrito como StateGraph. Vou mostrar a interface, o corretor ENEM, os guardrails, a persistência, o deploy e os testes."
**Rubrica:** R1, R7

## Cena 1 · 0:30–2:15 · Interface: plano + compra
**Fazer:** aba 💬 Assistente → botão **"Plano + compra BNCC"** (6º ano, frações). Total ~R$ 468 (dentro do limite, sem aprovação). **Depois MUDE para a aba 🛒 Pedro Escolar** → **Cotar** (pedido do kit de robótica já preenchido) → aparece ✋ aprovação (> R$ 2.000) → **Aprovar compra**.
**Falar:**
> "Peço um plano de aula de frações para o 6º ano. A trilha mostra o caminho: guardrail, roteador, copiloto e Pedro.
> O plano sai com a habilidade EF06MA07, e o Pedro cota só os materiais ligados a ela.
> Numa compra acima de dois mil reais, o grafo pausa e a coordenação aprova. Isso é human-in-the-loop.
> O Pedro nunca fecha a compra sozinho: quem responde pelo dinheiro é a coordenação."
**Tem que aparecer:** trilha colorida · código `EF06MA07` · chip BNCC na oferta · ✋ aprovação R$ 2.677,00 · alerta `ESC-BNCC-01`
**Rubrica:** R1, R5, R7, R10, R14, R15, R17

## Cena 2 · 2:15–4:35 · Corretor ENEM (terminal)
**Rodar:** `uv run python demo.py --cena 2`
**Falar:**
> "Agora o corretor de redação. Dez avaliadores especialistas rodam em paralelo, com streaming.
> Eles substituíram o corretor de um prompt só, que era um ponto único de falha.
> Aqui o watchdog pega um timeout no C3 e recupera na segunda tentativa.
> O consenso ponderado junta as notas, e o auditor encontra uma tentativa de prompt injection.
> Olhem a linha do consenso: se a diferença entre a avaliação analítica e a holística passa de 100 pontos no total ou 80 numa competência, aparece discrepância INEP True — é a mesma regra do INEP que chama um terceiro corretor. As notas mudam a cada execução, porque o modelo não é determinístico; o que importa é a regra.
> E, de qualquer forma, o auditor registra a injection e aplica a política da escola: revisão do professor obrigatória.
> Edito a C1 para 120 e o grafo retoma do ponto onde parou."
**Digitar no HITL:** `e` → `C1` → `120`
**Tem que aparecer:** `✓ avaliador Cx` · `⏱ WATCHDOG` → `recuperado` · `⚖ consenso` · `discrepância INEP: True/False` (varia) · `🔎 auditor: política: revisão do(a) professor(a) obrigatória` · `✋ CHECKPOINT HUMANO` · "Revisado por professor(a): sim"
**Rubrica:** R11, R14, R15, R17, R26, R27, R28

## Cena 3 · 4:35–5:25 · Guardrails e PII
**Rodar:** `uv run python demo.py --cena 3`
**Falar:**
> "Se alguém pede e-mail ou CPF de um aluno, o roteador manda para o nó bloqueado.
> E os dados pessoais são mascarados antes de chegar no modelo."
**Tem que aparecer:** `delega a 'bloqueado'` · `[BLOQUEADO]` · `PII mascarada: ['CPF','EMAIL','ESCOLA','NOME']`
**Rubrica:** R17, R25

## Cena 4 · 5:25–6:10 · Persistência
**Fazer:** fechar o terminal, abrir outro e rodar `uv run python demo.py --retomar`
**Falar:**
> "Fechei o terminal. Ao abrir de novo, a conversa da professora Ana continua: o estado ficou salvo no SQLite pelo checkpointer."
**Tem que aparecer:** `checkpoints persistidos nesta thread: 7` (ou mais) · histórico da thread `prof-ana-6A` · novo plano com `EF06MA07`
**Rubrica:** R2, R3

## Cena 5a · 6:10–6:40 · Deploy na LangGraph Platform (R18, 30 s)
**Mostrar/rodar:** `langgraph.json` no editor (5 s) · aba 2 `./project.sh start-demo` · navegador `http://127.0.0.1:2024/docs` · aba 1 `uv run python scripts/cliente_sdk.py`
**Falar:**
> "O deploy é na LangGraph Platform. O langgraph.json publica os quatro grafos, e o langgraph dev sobe a API com documentação OpenAPI.
> O cliente usa o SDK oficial: cria a thread, faz o run com stream nó a nó. Para produção, o Dockerfile foi gerado pelo langgraph dockerfile."
**Tem que aparecer:** `"graphs"` com `aula_viva, copiloto, corretor, pedro_escolar` · página `/docs` (Assistants, Threads, Thread Runs) · `stream → nó …` · `success`
**Rubrica:** R18

## Cena 5b · 6:40–7:25 · API, A2A e HITL pelo servidor
**Rodar:** aba 1 `uv run python scripts/cliente_deploy.py`
**Falar:**
> "O Agent Card A2A mostra o que o corretor sabe fazer.
> Pela API, a execução pausa no interrupt e retoma com a edição da C1, igual na interface."
**Tem que aparecer:** `/.well-known/agent.json` · `run 2 PAUSADO` → `run 3 (resume)`
**Rubrica:** R12, R15, R18

## Cena 5c · 7:25–7:55 · Double texting (R16, 30 s)
**Rodar:** `uv run python scripts/double_texting_real.py --video` e, enquanto roda, mostrar `POLITICA_DOUBLE_TEXTING` em `aula_viva/double_texting.py`
**Falar:**
> "A estratégia de double texting é explícita, por caso de uso: reject no corretor, enqueue no assistente, interrupt e rollback onde o pedido antigo ficou obsoleto.
> Dois pedidos na mesma thread: o reject devolve 409, o enqueue roda os dois, o interrupt para o primeiro e o rollback o apaga. Sem Gemini: o nó lento é configurável."
**Plano B:** aba 🔎 Bastidores → tabela "Double texting" com a última evidência (5 s).
**Tem que aparecer:** `reject → 2º pedido: HTTP 409` · `enqueue … run2=success` · `run1=interrupted` · `run1=apagado` · `2 runs criados`
**Rubrica:** R16

## Cena 6 · 7:55–8:40 · Testes
**Rodar:** `uv run pytest -q`
**Falar:**
> "Os testes cobrem o fluxo completo, inclusive o caminho BNCC, Copiloto e Pedro com alerta na aprovação."
**Tem que aparecer:** `60 passed, 1 skipped`
**Rubrica:** R1, R21

## Cena 7 · 8:40–9:20 · Erro real no LangSmith e avaliação (corte se faltar tempo)
**Mostrar:** `docs/evidencias/langsmith_erro_antes.png` (5 s) → clicar no link verde DEPOIS e abrir a árvore `avaliador × 10` (10 s) → depois `docs/figuras/f3_granularidades.png` (10 s)
**Falar:**
> "Agora um erro real que encontrei no LangSmith, na correção da redação R07.
> Antes, os dez avaliadores rodavam numa thread separada do watchdog e sumiam do trace: zero de dez visíveis, só quatro chamadas.
> O erro não era na nota, era de observabilidade. Com copy_context, cada avaliador aparece dentro do seu nó: dez de dez, catorze chamadas.
> Este é o trace público, depois da correção.
> E a avaliação foi feita em três níveis: resposta final, trajetória e cada passo. Os detalhes estão no relatório. Obrigado!"
**Tem que aparecer:** `ANTES … 0/10` × `DEPOIS … 10/10` · gráfico de granularidades
**Rubrica:** R19, R22, R23

---

### Cola rápida (decorar)
- Frase-chave: **"O professor planeja pela BNCC, o Pedro compra o que a BNCC pede, e a coordenação aprova."**
- Antes de gravar: **rm sqlite → `demo.py --cena 1 --auto` → ui-start → servidor parado (sobe na cena 5a com `./project.sh start-demo`)**
- Ordem das cenas: **Abertura → Interface → Corretor → Guardrails → Persistência → Platform (5a) → API/A2A (5b) → Double texting (5c) → Testes → LangSmith/Avaliação**
- Mnemônico: **"A Interface Corrige, Guarda, Persiste, Publica, Testa e Avalia."**
- Depois de gravar: **subir o vídeo no Google Drive Infnet → Compartilhar → "Qualquer pessoa com o link" → copiar o link → colar no comentário da entrega no Moodle** (junto com o GitHub e o YouTube não listado).
