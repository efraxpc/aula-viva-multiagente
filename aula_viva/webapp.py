"""Rotas HTTP customizadas montadas no servidor do `langgraph dev` (campo `http.app` do langgraph.json):
publica os Agent Cards A2A no caminho padrão de descoberta."""
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from aula_viva.a2a import CARD_COPILOTO, CARD_CORRETOR


async def agent_card(request):
    return JSONResponse(CARD_CORRETOR.model_dump())


async def agent_cards(request):
    return JSONResponse([CARD_CORRETOR.model_dump(), CARD_COPILOTO.model_dump()])


app = Starlette(routes=[Route("/.well-known/agent.json", agent_card), Route("/a2a/agents", agent_cards)])
