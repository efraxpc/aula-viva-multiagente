#!/usr/bin/env bash
# Aula Viva — comandos do dia a dia (mesmo padrão do projeto Pedro).
# Uso: ./project.sh {setup|start|start-demo|status|stop|restart|ui|ui-start|ui-stop|demo|retomar|test|avaliar|avaliar-pedro|help}
set -euo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
RUN_DIR="$PROJECT_DIR/storage/run"
PID_FILE="$RUN_DIR/langgraph.pid"
LOG_FILE="$RUN_DIR/langgraph.log"
PORT="${AULA_VIVA_PORT:-2024}"
UI_PORT="${AULA_VIVA_UI_PORT:-8501}"
UI_PID_FILE="$RUN_DIR/ui.pid"
UI_LOG_FILE="$RUN_DIR/ui.log"

cd "$PROJECT_DIR"
mkdir -p "$RUN_DIR"
export PYTHONIOENCODING=utf-8

need_uv() {
    command -v uv >/dev/null 2>&1 || {
        echo "uv não encontrado. Instale com: curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
        exit 1
    }
}

setup() {
    need_uv
    echo "→ Instalando dependências (Python 3.12 é baixado pelo uv se precisar)..."
    uv sync --python 3.12 --locked
    if [[ ! -f .env ]]; then
        cp .env.example .env
        echo "→ Criado .env a partir de .env.example. Preencha GOOGLE_API_KEY (opcional: LANGSMITH_API_KEY, SUPABASE_DB_URL)."
    fi
    echo "✓ Pronto."
}

ensure_setup() { [[ -d .venv ]] || setup; }

running_pid() {
    [[ -f "$PID_FILE" ]] || return 1
    local pid; pid="$(<"$PID_FILE")"
    [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null && { echo "$pid"; return 0; }
    rm -f "$PID_FILE"; return 1
}

port_up() { curl -s -m 2 "http://127.0.0.1:$PORT/ok" >/dev/null 2>&1; }

start() {
    ensure_setup
    if pid="$(running_pid)"; then echo "Já está ativo (pid $pid) em http://127.0.0.1:$PORT"; return; fi
    echo "→ Subindo o servidor LangGraph na porta $PORT..."
    nohup uv run langgraph dev --config "${LG_CONFIG:-langgraph.json}" --no-browser --no-reload --port "$PORT" >"$LOG_FILE" 2>&1 &
    echo $! >"$PID_FILE"
    for _ in $(seq 1 60); do
        if port_up; then
            echo "✓ Ativo: API http://127.0.0.1:$PORT  ·  Docs http://127.0.0.1:$PORT/docs"
            echo "  Studio: https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:$PORT"
            echo "  Teste ponta a ponta: uv run python scripts/cliente_deploy.py"
            return
        fi
        sleep 1
    done
    echo "✗ Não respondeu em 60 s. Veja o log: $LOG_FILE" >&2; tail -20 "$LOG_FILE" >&2; exit 1
}

stop() {
    if pid="$(running_pid)"; then
        kill "$pid" 2>/dev/null || true
        command -v taskkill >/dev/null 2>&1 && taskkill //PID "$pid" //T //F >/dev/null 2>&1 || true
        rm -f "$PID_FILE"; echo "✓ Parado."
    else
        echo "Não estava ativo."
    fi
}

status() {
    if pid="$(running_pid)" && port_up; then echo "Ativo (pid $pid) em http://127.0.0.1:$PORT"
    else echo "Parado."; fi
}

ui_pid() {
    [[ -f "$UI_PID_FILE" ]] || return 1
    local pid; pid="$(<"$UI_PID_FILE")"
    [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null && { echo "$pid"; return 0; }
    rm -f "$UI_PID_FILE"; return 1
}

ui_up() { curl -s -m 2 "http://127.0.0.1:$UI_PORT/_stcore/health" >/dev/null 2>&1; }

ui() {
    ensure_setup
    echo "→ Interface gráfica em http://localhost:$UI_PORT (Ctrl+C para sair)"
    uv run streamlit run app.py --server.port "$UI_PORT" --server.headless true
}

ui_start() {
    ensure_setup
    if pid="$(ui_pid)"; then echo "Interface já ativa (pid $pid) em http://localhost:$UI_PORT"; return; fi
    nohup uv run streamlit run app.py --server.port "$UI_PORT" --server.headless true >"$UI_LOG_FILE" 2>&1 &
    echo $! >"$UI_PID_FILE"
    for _ in $(seq 1 60); do
        if ui_up; then echo "✓ Interface ativa: http://localhost:$UI_PORT"; return; fi
        sleep 1
    done
    echo "✗ A interface não respondeu em 60 s. Veja o log: $UI_LOG_FILE" >&2; tail -20 "$UI_LOG_FILE" >&2; exit 1
}

ui_stop() {
    if pid="$(ui_pid)"; then
        kill "$pid" 2>/dev/null || true
        command -v taskkill >/dev/null 2>&1 && taskkill //PID "$pid" //T //F >/dev/null 2>&1 || true
        rm -f "$UI_PID_FILE"; echo "✓ Interface parada."
    else
        echo "Interface não estava ativa."
    fi
}

case "${1:-help}" in
    setup)   setup ;;
    start)   start ;;
    start-demo) LG_CONFIG=langgraph.demo.json start ;;   # modo dummy + nó lento 2,5 s (R16 ao vivo, sem Gemini)
    stop)    stop ;;
    restart) stop; start ;;
    status)  status; if pid="$(ui_pid)" && ui_up; then echo "Interface ativa (pid $pid) em http://localhost:$UI_PORT"; fi ;;
    ui)      ui ;;
    ui-start) ui_start ;;
    ui-stop) ui_stop ;;
    demo)    ensure_setup; shift; uv run python demo.py "$@" ;;
    retomar) ensure_setup; uv run python demo.py --retomar ;;
    test)    ensure_setup; uv run pytest -q ;;
    avaliar) ensure_setup; shift; uv run python scripts/avaliar.py "$@" ;;
    avaliar-pedro) ensure_setup; shift; uv run python scripts/avaliar_pedro.py "$@" ;;
    *) cat <<EOF
Aula Viva — comandos
  ./project.sh setup     instala tudo e cria o .env
  ./project.sh demo      demo completa no terminal (streaming + HITL)
  ./project.sh demo --pedro   só o Pedro Escolar (compras escolares + aprovação da coordenação)
  ./project.sh retomar   retoma a conversa salva (memória SQLite)
  ./project.sh start     sobe o servidor LangGraph (deploy) na porta $PORT
  ./project.sh status | stop | restart
  ./project.sh ui        interface gráfica (Streamlit) em http://localhost:$UI_PORT
  ./project.sh ui-start | ui-stop   a mesma interface em segundo plano
  ./project.sh test      roda os testes (offline)
  ./project.sh avaliar   avaliação em 3 granularidades (--langsmith para enviar)
  ./project.sh avaliar-pedro  avaliação do Pedro Escolar (5 pedidos; --langsmith --evidencia)
EOF
    ;;
esac
