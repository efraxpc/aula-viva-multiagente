# Caminho de produção do Aula Viva na LangGraph Platform (R18).
# Gerado por:  uv run langgraph dockerfile Dockerfile   (a partir de langgraph.json — 4 grafos + rotas HTTP A2A)
# Build/run:   docker build -t aula-viva-api .  &&  docker run --env-file .env -p 8123:8000 \
#                -e REDIS_URI=... -e DATABASE_URI=postgres://... aula-viva-api
# Alternativa equivalente: uv run langgraph build -t aula-viva-api  ·  langgraph up (sobe API + Postgres + Redis)
FROM langchain/langgraph-api:3.12

# -- Adding local package . --
COPY . /deps/aula-viva-multiagente
# -- End of local package . --

# -- Installing all local dependencies --
RUN for dep in /deps/*; do             echo "Installing $dep";             if [ -d "$dep" ]; then                 echo "Installing $dep";                 PYTHONDONTWRITEBYTECODE=1 uv --directory "$dep" pip install --system --no-cache-dir -c /api/constraints.txt -e .;             fi;         done
# -- End of local dependencies install --
ENV LANGGRAPH_HTTP='{"app": "/deps/aula-viva-multiagente/aula_viva/webapp.py:app"}'
ENV LANGSERVE_GRAPHS='{"aula_viva": "/deps/aula-viva-multiagente/aula_viva/servidor.py:grafo", "copiloto": "/deps/aula-viva-multiagente/aula_viva/servidor.py:copiloto", "corretor": "/deps/aula-viva-multiagente/aula_viva/servidor.py:corretor", "pedro_escolar": "/deps/aula-viva-multiagente/aula_viva/servidor.py:pedro_escolar"}'

# -- Ensure user deps didn't inadvertently overwrite langgraph-api
RUN mkdir -p /api/langgraph_api /api/langgraph_runtime /api/langgraph_license && touch /api/langgraph_api/__init__.py /api/langgraph_runtime/__init__.py /api/langgraph_license/__init__.py
RUN PYTHONDONTWRITEBYTECODE=1 uv pip install --system --no-cache-dir --no-deps -e /api
# -- End of ensuring user deps didn't inadvertently overwrite langgraph-api --
# -- Removing build deps from the final image ~<:===~~~ --
RUN pip uninstall -y pip setuptools wheel
RUN rm -rf /usr/local/lib/python*/site-packages/pip* /usr/local/lib/python*/site-packages/setuptools* /usr/local/lib/python*/site-packages/wheel* && find /usr/local/bin -name "pip*" -delete || true
RUN rm -rf /usr/lib/python*/site-packages/pip* /usr/lib/python*/site-packages/setuptools* /usr/lib/python*/site-packages/wheel* && find /usr/bin -name "pip*" -delete || true
RUN uv pip uninstall --system pip setuptools wheel && rm /usr/bin/uv /usr/bin/uvx

WORKDIR /deps/aula-viva-multiagente
