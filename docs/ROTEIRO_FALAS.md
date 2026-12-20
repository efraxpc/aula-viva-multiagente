# Roteiro com falas — vídeo Aula Viva (meta 9:15, máx. 10:00)

> Fale pouco e deixe a execução aparecer. Cada fala tem 1 a 3 frases curtas.
> Antes de gravar: `rm -f aula_viva.sqlite` · `./project.sh ui-start` · terminal com fonte grande · tela + webcam.

---

## Cena 0 · 0:00–0:30 · Abertura (diagrama nível 1)
**Mostrar:** `docs/diagramas/nivel1_visao_geral_branco.png`
**Falar:**
> "Olá, sou o Efrain. Este é o Aula Viva, um sistema multiagente de compras escolares guiado pela BNCC.
> O professor planeja pela BNCC, o Pedro compra o que a BNCC pede, e a coordenação aprova.
> O Pedro é o mesmo agente de compras do bloco anterior, agora reescrito como StateGraph."
**Rubrica:** R1, R7

## Cena 1 · 0:30–2:30 · Interface: plano + compra
**Fazer:** aba 💬 Assistente → botão **"Plano + compra BNCC"** (6º ano, frações). Depois aba 🛒 Pedro Escolar → **Cotar** kit de robótica → **Aprovar compra**.
**Falar:**
> "Peço um plano de aula de frações para o 6º ano. A trilha mostra o caminho: guardrail, roteador, copiloto e Pedro.
> O plano sai com a habilidade EF06MA07, e o Pedro cota só os materiais ligados a ela.
> Numa compra acima de dois mil reais, o grafo pausa e a coordenação aprova. Isso é human-in-the-loop."
**Tem que aparecer:** trilha colorida · código `EF06MA07` · chip BNCC na oferta · ✋ aprovação R$ 2.677,00 · alerta `ESC-BNCC-01`
**Rubrica:** R1, R5, R7, R10, R14, R15

## Cena 2 · 2:30–5:00 · Corretor ENEM (terminal)
**Rodar:** `uv run python demo.py --cena 2`
**Falar:**
> "Agora o corretor de redação. Dez avaliadores rodam em paralelo, com streaming.
> Aqui o watchdog pega um timeout no C3 e recupera na segunda tentativa.
> O consenso ponderado junta as notas, e o auditor encontra uma tentativa de prompt injection.
> Como houve divergência, o professor revisa: edito a C1 para 120 e o grafo retoma do ponto onde parou."
**Digitar no HITL:** `e` → `C1` → `120`
**Tem que aparecer:** `✓ avaliador Cx` · `⏱ WATCHDOG` → `recuperado` · `⚖ consenso` · `🔎 auditor` · `✋ CHECKPOINT HUMANO` · "Revisado por professor(a): sim"
**Rubrica:** R11, R14, R15, R17, R26, R27

## Cena 3 · 5:00–5:50 · Guardrails e PII
**Rodar:** `uv run python demo.py --cena 3`
**Falar:**
> "Se alguém pede e-mail ou CPF de um aluno, o roteador manda para o nó bloqueado.
> E os dados pessoais são mascarados antes de chegar no modelo."
**Tem que aparecer:** `delega a 'bloqueado'` · `[BLOQUEADO]` · `PII mascarada: ['CPF','EMAIL','ESCOLA','NOME']`
**Rubrica:** R17, R25

## Cena 4 · 5:50–6:35 · Persistência
**Fazer:** fechar o terminal, abrir outro e rodar `uv run python demo.py --retomar`
**Falar:**
> "Fechei o terminal. Ao abrir de novo, a conversa da professora Ana continua: o estado ficou salvo no SQLite pelo checkpointer."
**Tem que aparecer:** `checkpoints persistidos: N` · histórico da thread `prof-ana-6A`
**Rubrica:** R2, R3

## Cena 5 · 6:35–7:50 · Deploy, API e A2A
**Rodar:** aba 2 `uv run langgraph dev --no-browser --no-reload` · aba 1 `uv run python scripts/cliente_deploy.py`
**Falar:**
> "O mesmo grafo roda como servidor. O Agent Card A2A mostra o que o corretor sabe fazer.
> Pela API, a execução pausa no interrupt e retoma com a edição da C1, igual na interface."
**Tem que aparecer:** `/.well-known/agent.json` · `assistant`, `thread`, `run` · `run 2 PAUSADO` → `run 3 (resume)`
**Rubrica:** R12, R15, R18

## Cena 6 · 7:50–8:35 · Testes
**Rodar:** `uv run pytest -q`
**Falar:**
> "Os testes cobrem o fluxo completo, inclusive o caminho BNCC, Copiloto e Pedro com alerta na aprovação."
**Tem que aparecer:** `52 passed, 1 skipped`
**Rubrica:** R1, R21

## Cena 7 · 8:35–9:15 · Avaliação e erro real (corte se faltar tempo)
**Mostrar:** `docs/figuras/f3_granularidades.png` e `f6_erro_producao.png` (10 s cada)
**Falar:**
> "A avaliação foi feita em três níveis: resposta final, trajetória e cada passo.
> E aqui está um erro real de produção, antes e depois da correção. Os detalhes estão no relatório. Obrigado!"
**Rubrica:** R22, R23

---

### Cola rápida (decorar)
- Frase-chave: **"O professor planeja pela BNCC, o Pedro compra o que a BNCC pede, e a coordenação aprova."**
- Ordem das cenas: **Abertura → Interface → Corretor → Guardrails → Persistência → Deploy → Testes → Avaliação**
- Mnemônico: **"A Interface Corrige, Guarda, Persiste, Publica, Testa e Avalia."**
