#!/usr/bin/env bash
# 一键启动本项目（Flask 后端 + Vite 前端）。
# 端口被占用时自动 +1 探测，直到找到空闲端口；只管理本项目进程。
set -Eeuo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
BACKEND_DIR="$PROJECT_ROOT/crypto_quant"
FRONTEND_DIR="$PROJECT_ROOT/frontend"
STATE_DIR="$PROJECT_ROOT/logs"

BACKEND_PID_FILE="$STATE_DIR/backend.pid"
BACKEND_PORT_FILE="$STATE_DIR/backend.port"
BACKEND_LOG="$STATE_DIR/backend.log"
FRONTEND_PID_FILE="$STATE_DIR/frontend.pid"
FRONTEND_PORT_FILE="$STATE_DIR/frontend.port"
FRONTEND_LOG="$STATE_DIR/frontend.log"

BASE_BACKEND_PORT="${FLASK_PORT:-8501}"
BASE_FRONTEND_PORT="${FRONTEND_PORT:-3000}"

BACKEND_PID=""
BACKEND_PORT=""
FRONTEND_PID=""
FRONTEND_PORT=""
BACKEND_STARTED_NOW=0

log() { printf '[start] %s\n' "$*"; }
err() { printf '[start] 错误: %s\n' "$*" >&2; }

mkdir -p "$STATE_DIR"

# 选择 Python 解释器（优先项目根目录 .venv）
if [[ -x "$PROJECT_ROOT/.venv/bin/python" ]]; then
    PYTHON_BIN="$PROJECT_ROOT/.venv/bin/python"
elif [[ -x "$BACKEND_DIR/venv/bin/python" ]]; then
    PYTHON_BIN="$BACKEND_DIR/venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python3)"
elif command -v python >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python)"
else
    err "未找到 Python 解释器"
    exit 1
fi

# 返回 0 表示端口已被占用，返回 1 表示端口可用
port_in_use() {
    local port="$1"
    "$PYTHON_BIN" - "$port" <<'PY' 2>/dev/null
import socket
import sys

port = int(sys.argv[1])
for family, host in ((socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::")):
    try:
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    except OSError:
        continue
    try:
        sock.bind((host, port))
    except OSError:
        sys.exit(0)  # 已被占用
    finally:
        sock.close()
sys.exit(1)  # 空闲
PY
}

# 从起始端口开始逐个 +1 查找空闲端口，只向 stdout 输出最终端口
find_free_port() {
    local port="$1"
    while port_in_use "$port"; do
        printf '[start] 端口 %s 已被占用，尝试 %s\n' "$port" "$((port + 1))" >&2
        port=$((port + 1))
        if ((port > 65535)); then
            printf '[start] 错误: 没有可用端口\n' >&2
            return 1
        fi
    done
    printf '%s\n' "$port"
}

# 校验 PID 是否确实属于当前项目的对应服务，避免误杀其他项目进程
is_project_process() {
    local pid="$1" kind="$2"
    [[ "$pid" =~ ^[0-9]+$ ]] || return 1
    kill -0 "$pid" 2>/dev/null || return 1

    local stat
    stat="$(ps -o stat= -p "$pid" 2>/dev/null | tr -d '[:space:]' || true)"
    [[ -n "$stat" && "$stat" != Z* ]] || return 1

    local cwd cmdline
    cwd="$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)"
    cmdline="$(cat "/proc/$pid/cmdline" 2>/dev/null | tr '\0' ' ' || true)"

    case "$kind" in
        backend)
            [[ "$cwd" == "$BACKEND_DIR" || "$cwd" == "$BACKEND_DIR/"* ]] || return 1
            [[ "$cmdline" =~ (^|[[:space:]])-m[[:space:]]+dashboard\.app([[:space:]]|$) ]] ||
                [[ "$cmdline" == *"run_production.py"* ]] || return 1
            ;;
        frontend)
            [[ "$cwd" == "$FRONTEND_DIR" || "$cwd" == "$FRONTEND_DIR/"* ]] || return 1
            [[ "$cmdline" =~ (^|[[:space:]])([^[:space:]]*/)?node_modules/(\.bin/vite|vite/bin/vite\.js)([[:space:]]|$) ]] || return 1
            ;;
        *)
            return 1
            ;;
    esac
    return 0
}

terminate_pid() {
    local pid="$1" sig="${2:-TERM}"
    local pgid child
    pgid="$(ps -o pgid= -p "$pid" 2>/dev/null | tr -d '[:space:]' || true)"
    if [[ "$pgid" == "$pid" ]]; then
        kill -s "$sig" -- "-$pid" 2>/dev/null || kill -s "$sig" "$pid" 2>/dev/null || true
    else
        if command -v pgrep >/dev/null 2>&1; then
            while read -r child; do
                [[ -n "$child" ]] && terminate_pid "$child" "$sig"
            done < <(pgrep -P "$pid" 2>/dev/null || true)
        fi
        kill -s "$sig" "$pid" 2>/dev/null || true
    fi
}

http_ok() {
    local url="$1"
    if command -v curl >/dev/null 2>&1; then
        curl -fsS --connect-timeout 1 --max-time 2 "$url" >/dev/null 2>&1
    else
        "$PYTHON_BIN" - "$url" <<'PY' >/dev/null 2>&1
import sys
import urllib.request

try:
    urllib.request.urlopen(sys.argv[1], timeout=2).read()
except Exception:
    sys.exit(1)
PY
    fi
}

wait_for_http() {
    local url="$1" pid="$2" kind="$3" tries="${4:-60}"
    local i
    for ((i = 0; i < tries; i++)); do
        if http_ok "$url"; then
            return 0
        fi
        if ! is_project_process "$pid" "$kind"; then
            return 1
        fi
        sleep 0.5
    done
    return 1
}

# 读取 PID 文件；仅当进程仍存活且属于本项目时返回 PID
get_running_pid() {
    local pid_file="$1" kind="$2"
    [[ -f "$pid_file" ]] || return 1
    local pid
    pid="$(cat "$pid_file" 2>/dev/null || true)"
    if is_project_process "$pid" "$kind"; then
        printf '%s\n' "$pid"
        return 0
    fi
    rm -f "$pid_file"
    return 1
}

cleanup_failed_start() {
    local name="$1" pid="$2" kind="$3" pid_file="$4" port_file="$5" log_file="$6"
    err "$name 启动失败，日志最后 30 行（$log_file）："
    tail -n 30 "$log_file" >&2 || true
    if is_project_process "$pid" "$kind"; then
        terminate_pid "$pid" TERM
        sleep 0.5
        if is_project_process "$pid" "$kind"; then
            terminate_pid "$pid" KILL
        fi
    fi
    rm -f "$pid_file" "$port_file"
}

start_backend() {
    local pid port
    if pid="$(get_running_pid "$BACKEND_PID_FILE" backend)"; then
        port="$(cat "$BACKEND_PORT_FILE" 2>/dev/null || true)"
        if [[ -z "$port" ]]; then
            port="$(cat "/proc/$pid/environ" 2>/dev/null | tr '\0' '\n' |
                awk -F= '$1 == "FLASK_PORT" { print $2; exit }' || true)"
            [[ -n "$port" ]] || port="$BASE_BACKEND_PORT"
            printf '%s\n' "$port" >"$BACKEND_PORT_FILE"
        fi
        BACKEND_PID="$pid"
        BACKEND_PORT="$port"
        log "后端已在运行 (PID $pid, 端口 $port)"
        return 0
    fi
    rm -f "$BACKEND_PORT_FILE"

    if ! "$PYTHON_BIN" -c 'import flask' >/dev/null 2>&1; then
        err "后端依赖未安装（Flask）。请先执行: $PYTHON_BIN -m pip install -r $BACKEND_DIR/requirements.txt"
        return 1
    fi

    port="$(find_free_port "$BASE_BACKEND_PORT")" || return 1
    log "启动后端 (端口 $port)..."

    (
        cd "$BACKEND_DIR"
        exec setsid env FLASK_PORT="$port" "$PYTHON_BIN" -m dashboard.app
    ) </dev/null >>"$BACKEND_LOG" 2>&1 &
    pid=$!

    printf '%s\n' "$pid" >"$BACKEND_PID_FILE"
    printf '%s\n' "$port" >"$BACKEND_PORT_FILE"

    if ! wait_for_http "http://127.0.0.1:$port/health" "$pid" backend 60; then
        cleanup_failed_start "后端" "$pid" backend "$BACKEND_PID_FILE" "$BACKEND_PORT_FILE" "$BACKEND_LOG"
        return 1
    fi

    BACKEND_PID="$pid"
    BACKEND_PORT="$port"
    BACKEND_STARTED_NOW=1
    log "后端已启动 (PID $pid, http://127.0.0.1:$port)"
}

start_frontend() {
    local pid port vite_bin
    if pid="$(get_running_pid "$FRONTEND_PID_FILE" frontend)"; then
        port="$(cat "$FRONTEND_PORT_FILE" 2>/dev/null || true)"
        if [[ -z "$port" ]]; then
            port="$(cat "/proc/$pid/cmdline" 2>/dev/null | tr '\0' ' ' |
                sed -n 's/.*--port[ =]\([0-9][0-9]*\).*/\1/p' | head -n 1 || true)"
            [[ -n "$port" ]] || port="$BASE_FRONTEND_PORT"
            printf '%s\n' "$port" >"$FRONTEND_PORT_FILE"
        fi
        FRONTEND_PID="$pid"
        FRONTEND_PORT="$port"
        log "前端已在运行 (PID $pid, 端口 $port)"
        return 0
    fi
    rm -f "$FRONTEND_PORT_FILE"

    vite_bin="$FRONTEND_DIR/node_modules/.bin/vite"
    if [[ ! -x "$vite_bin" ]]; then
        if ! command -v npm >/dev/null 2>&1; then
            err "未找到 npm，无法启动前端"
            return 1
        fi
        log "未检测到前端依赖，执行 npm install ..."
        if ! (cd "$FRONTEND_DIR" && npm install) >>"$FRONTEND_LOG" 2>&1; then
            err "npm install 失败，日志: $FRONTEND_LOG"
            return 1
        fi
    fi

    port="$(find_free_port "$BASE_FRONTEND_PORT")" || return 1
    log "启动前端 (端口 $port, 代理 -> http://127.0.0.1:$BACKEND_PORT)..."

    (
        cd "$FRONTEND_DIR"
        exec setsid env VITE_API_TARGET="http://127.0.0.1:$BACKEND_PORT" \
            "$vite_bin" --host 127.0.0.1 --port "$port" --strictPort
    ) </dev/null >>"$FRONTEND_LOG" 2>&1 &
    pid=$!

    printf '%s\n' "$pid" >"$FRONTEND_PID_FILE"
    printf '%s\n' "$port" >"$FRONTEND_PORT_FILE"

    if ! wait_for_http "http://127.0.0.1:$port/" "$pid" frontend 60; then
        cleanup_failed_start "前端" "$pid" frontend "$FRONTEND_PID_FILE" "$FRONTEND_PORT_FILE" "$FRONTEND_LOG"
        return 1
    fi

    FRONTEND_PID="$pid"
    FRONTEND_PORT="$port"
    log "前端已启动 (PID $pid, http://127.0.0.1:$port)"
}

if ! start_backend; then
    exit 1
fi

if ! start_frontend; then
    if [[ "$BACKEND_STARTED_NOW" == "1" ]]; then
        log "前端启动失败，回滚本次启动的后端 (PID $BACKEND_PID)..."
        if is_project_process "$BACKEND_PID" backend; then
            terminate_pid "$BACKEND_PID" TERM
            sleep 0.5
            if is_project_process "$BACKEND_PID" backend; then
                terminate_pid "$BACKEND_PID" KILL
            fi
        fi
        rm -f "$BACKEND_PID_FILE" "$BACKEND_PORT_FILE"
    fi
    exit 1
fi

printf '\n'
log "服务已就绪："
log "  后端: http://127.0.0.1:$BACKEND_PORT  (PID $BACKEND_PID)"
log "  前端: http://127.0.0.1:$FRONTEND_PORT  (PID $FRONTEND_PID)"
log "  日志: $BACKEND_LOG"
log "        $FRONTEND_LOG"
log "停止服务: ./stop.sh"
