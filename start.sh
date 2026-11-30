#!/bin/sh
set -eu

ROOT_DIR=$(CDPATH= cd "$(dirname "$0")" && pwd)
RUN_DIR="$ROOT_DIR/.run"
API_PORT=8000
WEB_PORT=3000
ACTION=${1:-start}
API_PID_FILE="$RUN_DIR/api.pid"
WEB_PID_FILE="$RUN_DIR/web.pid"

mkdir -p "$RUN_DIR"

require_command() {
    if ! command -v "$1" >/dev/null 2>&1; then
        printf 'Required command not found: %s\n' "$1" >&2
        return 1
    fi
}

listener_pids() {
    lsof -nP -t -iTCP:"$1" -sTCP:LISTEN 2>/dev/null | sort -u || true
}

get_lan_ip() {
    route_interface=$(route -n get default 2>/dev/null | awk '/interface:/{print $2; exit}')
    for interface in "$route_interface" en0 en1; do
        if [ -n "$interface" ]; then
            lan_ip=$(ipconfig getifaddr "$interface" 2>/dev/null || true)
            if [ -n "$lan_ip" ]; then
                printf '%s\n' "$lan_ip"
                return
            fi
        fi
    done
}

get_tailscale_ip() {
    if command -v tailscale >/dev/null 2>&1; then
        tailscale ip -4 2>/dev/null || true
    fi
}

process_command() {
    ps -p "$1" -o command= 2>/dev/null || true
}

process_cwd() {
    lsof -a -p "$1" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -n 1 || true
}

is_managed_process() {
    candidate_pid=$1
    candidate_service=$2
    candidate_cwd=$(process_cwd "$candidate_pid")
    candidate_command=$(process_command "$candidate_pid")

    case "$candidate_service:$candidate_cwd:$candidate_command" in
        api:"$ROOT_DIR/api":*"uvicorn app.main:app"*) return 0 ;;
        web:"$ROOT_DIR/frontend":*"next dev --hostname 0.0.0.0"*) return 0 ;;
        web:"$ROOT_DIR/frontend":*"next-server ("*) return 0 ;;
        *) return 1 ;;
    esac
}

check_port_owner() {
    service=$1
    port=$2
    pids=$(listener_pids "$port")

    for pid in $pids; do
        if ! is_managed_process "$pid" "$service"; then
            printf 'Port %s is occupied by a process this script will not stop (PID %s).\n' \
                "$port" "$pid" >&2
            printf 'Inspect it with: lsof -nP -iTCP:%s -sTCP:LISTEN\n' "$port" >&2
            return 1
        fi
    done
}

wait_for_port_release() {
    port=$1
    attempts=0
    while [ -n "$(listener_pids "$port")" ]; do
        attempts=$((attempts + 1))
        if [ "$attempts" -ge 20 ]; then
            printf 'Timed out waiting for port %s to be released.\n' "$port" >&2
            return 1
        fi
        sleep 0.25
    done
}

stop_service() {
    service=$1
    port=$2
    stopped_pids=""

    for pid in $(listener_pids "$port"); do
        if is_managed_process "$pid" "$service"; then
            printf 'Stopping existing %s server (PID %s, port %s)...\n' \
                "$service" "$pid" "$port"
            parent_pid=$(ps -p "$pid" -o ppid= 2>/dev/null | tr -d ' ')
            if [ -n "$parent_pid" ] && is_managed_process "$parent_pid" "$service"; then
                printf 'Stopping its managed parent process (PID %s)...\n' "$parent_pid"
                kill "$parent_pid" 2>/dev/null || true
                stopped_pids="$stopped_pids $parent_pid"
            fi
            kill "$pid" 2>/dev/null || true
            stopped_pids="$stopped_pids $pid"
        fi
    done
    if ! wait_for_port_release "$port" 2>/dev/null; then
        for pid in $stopped_pids; do
            if is_managed_process "$pid" "$service"; then
                printf 'Force-stopping unresponsive %s process (PID %s)...\n' \
                    "$service" "$pid"
                kill -KILL "$pid" 2>/dev/null || true
            fi
        done
        wait_for_port_release "$port"
    fi
}

show_status() {
    service=$1
    port=$2
    url=$3
    pids=$(listener_pids "$port")
    if [ -z "$pids" ]; then
        printf '%s: stopped (port %s is free)\n' "$service" "$port"
    elif curl -fsS "$url" >/dev/null 2>&1; then
        printf '%s: responding at %s (PIDs %s)\n' \
            "$service" "$url" "$(printf '%s' "$pids" | tr '\n' ' ')"
    else
        printf '%s: listening on port %s but not responding at %s (PID %s)\n' \
            "$service" "$port" "$url" "$(printf '%s' "$pids" | tr '\n' ' ')"
    fi
}

stop_servers() {
    check_port_owner api "$API_PORT"
    check_port_owner web "$WEB_PORT"
    stop_service api "$API_PORT"
    stop_service web "$WEB_PORT"
    rm -f "$API_PID_FILE" "$WEB_PID_FILE"
}

wait_for_url() {
    service=$1
    url=$2
    pid=$3
    log_file=$4
    attempts=0

    while ! curl -fsS "$url" >/dev/null 2>&1; do
        attempts=$((attempts + 1))
        if ! kill -0 "$pid" 2>/dev/null || [ "$attempts" -ge 30 ]; then
            printf '%s did not become ready. Recent log output:\n' "$service" >&2
            tail -n 40 "$log_file" >&2 || true
            return 1
        fi
        sleep 1
    done
}

start_servers() {
    require_command lsof
    require_command curl
    require_command nohup
    if ! command -v node >/dev/null 2>&1; then
        if [ -x "$RUN_DIR/node/bin/node" ]; then
            PATH="$RUN_DIR/node/bin:$PATH"
            export PATH
        else
            printf 'Node.js 20 or newer is required. On macOS, install it with: brew install node\n' >&2
            printf 'Alternatively, install it from https://nodejs.org/en/download\n' >&2
            printf 'No existing server processes were stopped.\n' >&2
            return 1
        fi
    fi
    if ! command -v npm >/dev/null 2>&1; then
        printf 'npm is missing. Reinstall Node.js 20 or newer, which includes npm.\n' >&2
        printf 'No existing server processes were stopped.\n' >&2
        return 1
    fi

    node_major=$(node -p 'Number(process.versions.node.split(".")[0])')
    if [ "$node_major" -lt 20 ]; then
        printf 'Node.js 20 or newer is required (found %s).\n' "$node_major" >&2
        return 1
    fi

    if [ -x "$ROOT_DIR/api/.venv/bin/python" ]; then
        python="$ROOT_DIR/api/.venv/bin/python"
    else
        require_command python3
        python=$(command -v python3)
    fi
    if ! "$python" -c 'import fastapi, feedparser, httpx, trafilatura, uvicorn' >/dev/null 2>&1; then
        printf 'Backend dependencies are missing. Run: cd api && python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt\n' >&2
        return 1
    fi
    if [ ! -x "$ROOT_DIR/frontend/node_modules/.bin/next" ]; then
        printf 'Frontend dependencies are missing. Run: cd frontend && npm install\n' >&2
        return 1
    fi

    check_port_owner api "$API_PORT"
    check_port_owner web "$WEB_PORT"
    stop_service api "$API_PORT"
    stop_service web "$WEB_PORT"
    rm -f "$API_PID_FILE" "$WEB_PID_FILE"

    (
        cd "$ROOT_DIR/api"
        nohup "$python" -m uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" \
            >"$RUN_DIR/api.log" 2>&1 </dev/null &
        echo "$!" >"$API_PID_FILE"
    )
    api_pid=$(cat "$API_PID_FILE")
    wait_for_url "API" "http://127.0.0.1:$API_PORT/api/health" "$api_pid" "$RUN_DIR/api.log"

    lan_ip=$(get_lan_ip)
    tailscale_ip=$(get_tailscale_ip)
    allowed_dev_origins=$lan_ip
    if [ -n "$tailscale_ip" ]; then
        if [ -n "$allowed_dev_origins" ]; then
            allowed_dev_origins="$allowed_dev_origins,$tailscale_ip"
        else
            allowed_dev_origins=$tailscale_ip
        fi
    fi
    (
        cd "$ROOT_DIR/frontend"
        NEWS_AGENT_ALLOWED_DEV_ORIGINS="$allowed_dev_origins" \
            nohup ./node_modules/.bin/next dev --hostname 0.0.0.0 --port "$WEB_PORT" \
            >"$RUN_DIR/web.log" 2>&1 </dev/null &
        echo "$!" >"$WEB_PID_FILE"
    )
    web_pid=$(cat "$WEB_PID_FILE")
    wait_for_url "Web app" "http://127.0.0.1:$WEB_PORT/api/health" "$web_pid" "$RUN_DIR/web.log"

    printf '\nNews Intelligence is running:\n'
    printf '  Local: http://localhost:%s\n' "$WEB_PORT"
    if [ -n "$lan_ip" ]; then
        printf '  Wi-Fi: http://%s:%s\n' "$lan_ip" "$WEB_PORT"
    else
        printf "  Phone: use this Mac's local network IP with port %s\n" "$WEB_PORT"
    fi
    if [ -n "$tailscale_ip" ]; then
        printf '  Tailscale: http://%s:%s\n' "$tailscale_ip" "$WEB_PORT"
    fi
    printf '  Logs:  %s\n' "$RUN_DIR"
}

case "$ACTION" in
    start|restart)
        start_servers
        ;;
    stop)
        require_command lsof
        stop_servers
        printf 'News Intelligence servers stopped.\n'
        ;;
    status)
        require_command lsof
        require_command curl
        show_status "API" "$API_PORT" "http://127.0.0.1:$API_PORT/api/health"
        show_status "Web app" "$WEB_PORT" "http://127.0.0.1:$WEB_PORT/api/health"
        ;;
    *)
        printf 'Usage: %s [start|restart|stop|status]\n' "$0" >&2
        exit 2
        ;;
esac
