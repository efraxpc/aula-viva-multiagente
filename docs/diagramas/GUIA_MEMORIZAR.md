# Guía para memorizar la arquitectura de Aula Viva

Tres niveles, de lo macro a lo micro. Para cada uno: la historia (para decir en voz alta), el mnemónico y 10 flashcards. Al final, el pitch de 60 s en portugués para el video.

---

## Nivel 1 — Visión general

![Nivel 1](nivel1_visao_geral.png)

**Mnemónico: E-G-R-A-H-M-O**: "*Ela Guarda Respostas Antes de Humanos Mandarem Ok*".
**E**ntrada · **G**uardrails · **R**oteador · **A**gentes · **H**umano · **M**emória · **O**bservação.

**Historia (en voz alta):**

1. El profesor o la coordinación escribe un pedido en la interfaz: Streamlit o la API de `langgraph dev`.
2. Antes de cualquier LLM, `higienizar` recorta el historial y `guardrail_entrada` enmascara los datos personales.
3. El `roteador` (Agent Router) extrae la intención con Pydantic y la busca en la whitelist `CAPABILITY_GRAPH`.
4. Según la intención va a uno de 3 subgrafos: `copiloto`, `corretor` o `pedro_escolar`. Si no está en la whitelist, va a `bloqueado`. Si el profesor pide plan + materiales, el `copiloto` termina en `materiais_do_plano`, que le pasa al `pedro_escolar` los ítems con los códigos BNCC del plan (la BNCC es el puente: "el profesor planifica por la BNCC, Pedro compra lo que la BNCC pide y la coordinación aprueba").
5. Cuando hay una decisión importante (una nota discrepante o una compra > R$ 2.000), un humano aprueba vía `interrupt`.
6. `responder` arma la respuesta y aplica `guardrail_saida`; la UI la muestra en streaming.
7. Todo queda guardado en el checkpointer SQLite por `thread_id`, el conocimiento viene de Supabase pgvector y cada paso queda trazado en LangSmith.

**Flashcards**

1. ¿Cuáles son los 3 subgrafos? → `copiloto`, `corretor`, `pedro_escolar`.
2. ¿Qué nodo es el primer LLM? → `roteador`.
3. ¿Qué corre siempre antes del primer LLM? → `higienizar` → `guardrail_entrada` (aristas fijas, sin condición).
4. ¿Qué es `CAPABILITY_GRAPH`? → La whitelist (acción, recurso) → agente; lo que está fuera va a `bloqueado`.
5. ¿Dónde vive la memoria? → Checkpointer SQLite, por `thread_id`.
6. ¿Dónde vive el conocimiento? → Supabase pgvector: habilidades BNCC, descriptores INEP y políticas de compras (con fallback TF-IDF local).
7. ¿Qué hace `responder`? → Compone la respuesta del especialista y aplica `guardrail_saida` (PII residual + aviso de IA).
8. ¿Cómo pasa el Copiloto al Pedro Escolar? → `copiloto` → `materiais_do_plano` → `pedro_escolar` (clave compartida `pedido_compra`).
9. ¿Dónde se ve la observabilidad? → En LangSmith (proyecto aula-viva) y en el TracerLocal JSONL.
10. ¿En qué nivel del espectro está el sistema? → "Router que delega a agentes": router arriba, chain en el Corretor, agente ReAct en el Copiloto.

---

## Nivel 2 — Dentro de cada subgrafo

![Nivel 2](nivel2_subgrafos.png)

**Mnemónicos:** Copiloto **P-B-G-D-R** (Planeja, Busca, Gera, DUA, Revisa) · Corretor **P-D-C-A-H-D** ("PDCA + Humano + Devolutiva") · Pedro **I-V-B-C-C-P-E** (Interpreta, Valida, Busca, CEP, Compara, Políticas, Explica).

**Historia:**

1. Copiloto: `planejador` hace un plan de pasos (Plan-and-Execute) y `despachar` ejecuta cada paso.
2. `buscador_agente` ⇄ `ferramentas` es un ReAct con ToolNode que busca habilidades BNCC. Después `gerador` crea el plan y los ejercicios, `adaptador_dua` adapta para TEA/TDAH/dislexia y `revisor` critica y puede volver al `gerador` (Reflexion).
3. Corretor: `preparar`, y luego `distribuir` lanza 10 `avaliador` en paralelo con `Send` (C1..C5 × analítica/holística), protegidos por un watchdog.
4. `consenso` hace el promedio ponderado; `auditor` aplica la regla INEP y, si hay discrepancia, `hitl` pausa para el profesor. Luego vienen `devolutiva` y `compor`.
5. Pedro Escolar: `interpretar` (LLM) → `validar_pedido` (código) → `buscador_agente` ReAct → `consultar_cep` → `comparar_ofertas` en código → `consultar_politicas` RAG → `verificar` → `explicar` → `aprovacao_coordenacao` si > R$ 2.000.
6. La memoria compartida (`AulaVivaState`) sólo recibe el resultado consolidado: `plano`, `correcao` o `compra`.
7. Lo privado (`msgs_react`, `avaliacoes`, `comparacoes`…) se queda dentro del subgrafo porque el padre no declara esas claves.

**Flashcards**

1. ¿Qué patrón usa el Copiloto? → Plan-and-Execute + ReAct + Reflexion.
2. ¿Qué herramientas tiene el ReAct del Copiloto? → `buscar_habilidade_bncc` y `consultar_codigo_bncc`.
3. ¿Qué nodo hace el loop de Reflexion? → `revisor`, que puede volver al `gerador`.
4. ¿Cuántos avaliadores corren y cómo? → 10, en paralelo con `Send`: 5 competencias × 2 pasadas.
5. ¿Los avaliadores ven las notas de los otros? → No: cada `Send` lleva sólo su competencia, su pasada, la redacción y el tema.
6. ¿Qué pesos usa el `consenso`? → Analítica 0,565 y holística 0,435 (calibrados con 1/(MAE+10)).
7. ¿Qué hace el Pedro con números? → Los calcula en código (centavos) en `validar_pedido`/`comparar_ofertas`; el LLM sólo interpreta y explica.
8. ¿Cuándo interrumpe el Pedro? → Si el total supera R$ 2.000 → `aprovacao_coordenacao`.
9. Da 3 claves privadas. → `msgs_react`, `avaliacoes`, `comparacoes` (también `consenso`, `rascunho`, `politicas`).
10. ¿Qué memoria compartida es de largo plazo? → `preferencias_compra`, que sólo se graba si el profesor lo pide explícitamente.

---

## Nivel 3 — Una petición de punta a punta ("Corrija esta redação")

![Nivel 3](nivel3_fluxo_requisicao.png)

**Frase guía (9 palabras):** "*Máscara, Rota, Dez, Cão, Média, Juiz, Humano, Saída, Rastro*": PII · roteador · 10 avaliadores · watchdog (el "perro guardián") · consenso · auditor · HITL · guardrail de salida · LangSmith.

**Historia:**

1. El profesor envía la redacción; el grafo corre en un `thread_id` y cada nodo guarda un checkpoint en SQLite.
2. `guardrail_entrada` enmascara CPF/e-mail/nombre en orden fijo, antes del primer LLM.
3. `roteador` extrae `Intencao(corrigir, redacao)` → whitelist → `corretor`.
4. `distribuir` hace el fan-out con `Send` a 10 avaliadores. Si uno tarda > 45 s, el watchdog reintenta con backoff (hasta 3 veces).
5. `consenso`: nota = Σ(nota·peso)/Σpeso; si las pasadas difieren > 40, hay una ronda de ajuste.
6. `auditor`: > 80 en una competencia o > 100 en el total = discrepancia → `hitl` hace `interrupt`; el profesor decide y se retoma con `Command(resume)`.
7. `devolutiva` → `compor` → `responder` con `guardrail_saida`; la UI hace streaming y todo el trace queda en LangSmith.

| Mecanismo | Rúbrica | Aula |
|---|---|---|
| Checkpoint / thread_id | R2 | 1 |
| Trim + RemoveMessage | R3 | 1 |
| Orden fija PII + guardrails | R17 | 2 · 5 |
| Agent Router + whitelist | R7 · R25 | 3 · 7 |
| Send fan-out / memoria privada | R8 · R10 | 3 |
| Watchdog + retry | R27 · R23 | 7 · 6 |
| Consenso ponderado | R26 · R11 | 7 |
| Auditor INEP | R11 · R27 | 3 · 7 |
| interrupt / resume | R15 | 4 |
| Reflexion (devolutiva/revisor) | R6 | 2 |
| Streaming + salida estructurada | R14 | 4 |
| LangSmith / evaluación | R19 · R21 · R23 | 6 |

**Flashcards**

1. ¿Qué pasa con un CPF en la redacción? → `guardrail_entrada` lo cambia por `[CPF]` antes de cualquier LLM.
2. ¿Qué intención extrae el router? → `acao=corrigir`, `recurso=redacao` → `corretor`.
3. ¿Qué es el `thread_id`? → La llave de la conversación en el checkpointer; permite pausar y retomar.
4. ¿Timeout y reintentos del watchdog? → 45 s, 3 intentos con backoff exponencial y fallback degradado.
5. ¿Qué bug corrigió el watchdog (R23)? → `ThreadPoolExecutor` perdía los contextvars y los traces desaparecían; se corrigió con `copy_context().run`.
6. ¿Fórmula del consenso? → Promedio ponderado Σ(nota·peso)/Σpeso, ajustado al nivel válido (0, 40, …, 200).
7. ¿Regla del auditor? → Diferencia > 80 en una competencia o > 100 en el total.
8. ¿Cómo se retoma el HITL? → `Command(resume=...)` en el mismo `thread_id` (en la API: `command: {resume}`).
9. ¿Qué agrega `guardrail_saida`? → Quita PII residual y agrega el aviso de "gerado por IA".
10. ¿Qué modos de stream usa la UI? → `stream_mode=["updates","custom"]` con `subgraphs=True`.

---

## Pitch de 60 segundos (pt-BR, para el video)

> O Aula Viva é um sistema multiagente de compras escolares guiado pela BNCC, em LangGraph: **o professor planeja pela BNCC, o Pedro compra o que a BNCC pede, e a coordenação aprova.** É o mesmo domínio do meu agente anterior, compras assistidas: o Pedro foi reescrito como StateGraph. A arquitetura cabe numa sigla: **E-G-R-A-H-M-O**.
> **Entrada**: o professor fala pela interface Streamlit ou pela API do langgraph dev.
> **Guardrails**: antes de qualquer LLM, uma ordem fixa mascara dados pessoais dos alunos.
> **Roteador**: um Agent Router extrai a intenção com Pydantic e só deixa passar o que está na whitelist.
> **Agentes**: três subgrafos. O Copiloto planeja a aula pela BNCC (Plan-and-Execute, ReAct e Reflexion) e deriva os materiais por habilidade. O Pedro Escolar recebe os códigos BNCC do plano, cota e compara as lojas em código e sinaliza item sem vínculo com o plano. O Corretor ENEM, terceiro agente, avalia as cinco competências em paralelo, faz consenso ponderado e passa por um auditor com a regra do INEP.
> **Humano**: quando há discrepância na nota ou compra acima de dois mil reais, o grafo pausa com interrupt e o professor ou a coordenação decide.
> **Memória**: checkpointer SQLite por thread e conhecimento no Supabase pgvector.
> **Observação**: cada passo vira um trace no LangSmith.
> Ou seja: o sistema propõe e o humano decide.
