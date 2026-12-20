"""Ponto de entrada do deploy LangGraph Platform / `langgraph dev` (R18).

A plataforma injeta seu próprio checkpointer (Postgres na Cloud; em memória/arquivo no `langgraph dev`),
então o grafo é exportado SEM checkpointer. Assistants, threads e runs passam a ser recursos da API:
  POST /assistants/search · POST /threads · POST /threads/{id}/runs/wait · GET /threads/{id}/state

Grafos publicados em `langgraph.json` (cada um vira um assistant próprio na API):
  aula_viva (supervisor completo) · copiloto (BNCC) · corretor (ENEM, 10 avaliadores + HITL) · pedro_escolar (compras)
A estratégia de double texting de cada um está em `aula_viva/double_texting.py::POLITICA_DOUBLE_TEXTING`.
"""
from aula_viva.copiloto import construir_copiloto
from aula_viva.corretor import construir_corretor
from aula_viva.grafo import construir_grafo
from aula_viva.observabilidade import configurar_langsmith
from aula_viva.pedro_escolar import construir_pedro_escolar

configurar_langsmith()
grafo = construir_grafo()
copiloto = construir_copiloto()
corretor = construir_corretor()
pedro_escolar = construir_pedro_escolar()
