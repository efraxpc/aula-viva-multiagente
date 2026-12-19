"""Ponto de entrada do deploy LangGraph Platform / `langgraph dev` (R18).

A plataforma injeta seu próprio checkpointer (Postgres na Cloud; em memória/arquivo no `langgraph dev`),
então o grafo é exportado SEM checkpointer. Assistants, threads e runs passam a ser recursos da API:
  POST /assistants/search · POST /threads · POST /threads/{id}/runs/wait · GET /threads/{id}/state
"""
from aula_viva.grafo import construir_grafo
from aula_viva.observabilidade import configurar_langsmith

configurar_langsmith()
grafo = construir_grafo()
