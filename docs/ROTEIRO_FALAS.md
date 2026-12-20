# Roteiro com falas — vídeo Aula Viva (meta 9:20, máx. 9:30)

> Fale pouco e deixe a execução aparecer. Cada fala tem 1 a 3 frases curtas.
> Antes de gravar (fora do vídeo): `rm -f aula_viva.sqlite` · **`uv run python demo.py --cena 1 --auto`** (cria a thread da professora Ana; sem isso a cena 4 mostra 0 checkpoints) · `./project.sh ui-start` · abrir `docs/evidencias/langsmith_erro_antes.png` numa aba · terminal com fonte grande · tela + webcam.

---

## Cena 0 · 0:00–0:30 · Abertura (diagrama nível 1)
**Mostrar:** `docs/diagramas/nivel1_visao_geral_branco.png`
**Falar:**
> "Olá, sou o Efrain. Este é o Aula Viva, um sistema multiagente de compras escolares guiado pela BNCC.
> O professor planeja pela BNCC, o Pedro compra o que a BNCC pede, e a coordenação aprova.
> O Pedro é o mesmo agente de compras do bloco anterior, agora reescrito como StateGraph."
**Rubrica:** R1, R7

## Cena 1 · 0:30–2:15 · Interface: plano + compra
**Fazer:** aba 💬 Assistente → botão **"Plano + compra BNCC"** (6º ano, frações). Depois aba 🛒 Pedro Escolar → **Cotar** kit de robótica → **Aprovar compra**.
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
> Não houve discrepância entre as avaliações: a tela mostra `discrepância INEP: False`. Quem pausa é o auditor: ele registra a injection e aplica a política da escola, revisão do professor obrigatória.
> Edito a C1 para 120 e o grafo retoma do ponto onde parou."
**Digitar no HITL:** `e` → `C1` → `120`
**Tem que aparecer:** `✓ avaliador Cx` · `⏱ WATCHDOG` → `recuperado` · `⚖ consenso` · `discrepância INEP: False` · `🔎 auditor: política: revisão do(a) professor(a) obrigatória` · `✋ CHECKPOINT HUMANO` · "Revisado por professor(a): sim"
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

## Cena 5 · 6:10–7:55 · Deploy, API, A2A e double-texting
**Rodar:** aba 2 `./project.sh start` · aba 1 `uv run python scripts/cliente_deploy.py` e depois `uv run python scripts/double_texting_real.py --video` (~15 s)
**Falar:**
> "O mesmo grafo roda como servidor. O Agent Card A2A mostra o que o corretor sabe fazer.
> Pela API, a execução pausa no interrupt e retoma com a edição da C1, igual na interface."
> (double-texting) "Agora dois pedidos na mesma thread, quase juntos. Com reject o servidor recusa com 409; com interrupt o primeiro para e o novo roda.
> Na correção eu uso outra regra: a mesma redação não é corrigida duas vezes, e pedido diferente vai para a fila."
**Plano B (sem Gemini ou sem o 409 ao vivo):** manter o comando acima como principal; se o `reject → HTTP 409` não aparecer, abrir `docs/evidencias/double_texting_real.json` por ~5 s e falar:
> "Sem o modelo ao vivo o primeiro run termina antes do segundo chegar. A execução real com o Gemini está salva aqui: o reject devolveu 409, o interrupt parou o primeiro run e o rollback o apagou."

**Tem que aparecer:** `/.well-known/agent.json` · `assistant`, `thread`, `run` · `run 2 PAUSADO` → `run 3 (resume)` · `reject → HTTP 409` · `interrupted, … success`
**Rubrica:** R12, R15, R16, R18

## Cena 6 · 7:55–8:40 · Testes
**Rodar:** `uv run pytest -q`
**Falar:**
> "Os testes cobrem o fluxo completo, inclusive o caminho BNCC, Copiloto e Pedro com alerta na aprovação."
**Tem que aparecer:** `53 passed, 1 skipped`
**Rubrica:** R1, R21

## Cena 7 · 8:40–9:20 · Erro real no LangSmith e avaliação (corte se faltar tempo)
**Mostrar:** `docs/evidencias/langsmith_erro_antes.png` (≤ 15 s) e depois `docs/figuras/f3_granularidades.png` (10 s)
**Falar:**
> "Este é um erro real, visto no LangSmith: antes da correção os dez avaliadores sumiam do trace; depois aparecem todos.
> E a avaliação foi feita em três níveis: resposta final, trajetória e cada passo. Os detalhes estão no relatório. Obrigado!"
**Tem que aparecer:** `ANTES … 0/10` × `DEPOIS … 10/10` · gráfico de granularidades
**Rubrica:** R19, R22, R23

---

### Cola rápida (decorar)
- Frase-chave: **"O professor planeja pela BNCC, o Pedro compra o que a BNCC pede, e a coordenação aprova."**
- Antes de gravar: **rm sqlite → `demo.py --cena 1 --auto` → ui-start → servidor parado (sobe na cena 5)**
- Ordem das cenas: **Abertura → Interface → Corretor → Guardrails → Persistência → Deploy + double-texting → Testes → LangSmith/Avaliação**
- Mnemônico: **"A Interface Corrige, Guarda, Persiste, Publica, Testa e Avalia."**
- Depois de gravar: **subir o vídeo no Google Drive Infnet → Compartilhar → "Qualquer pessoa com o link" → copiar o link → colar no comentário da entrega no Moodle** (junto com o GitHub e o YouTube não listado).
