#!/usr/bin/env bash
# 一键停止本项目启动的 Flask 后端与 Vite 前端。
# 只终止经校验属于当前项目目录的进程，不会影响其他项目。
set -Eeuo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
BACKEND_DIR="$PROJECT_ROOT/crypto_quant"
FRONTEND_DIR="$PROJECT_ROOT/frontend"
STATE_DIR="$PROJECT_ROOT/logs"

BACKEND_PID_FILE="$STATE_DIR/backend.pid"
BACKEND_PORT_FILE="$STATE_DIR/backend.port"
FRONTEND_PID_FILE="$STATE_DIR/frontend.pid"
FRONTEND_PORT_FILE="$STATE_DIR/frontend.port"

log() { printf '[stop] %s\n' "$*"; }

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

stop_service() {
    local name="$1" kind="$2" pid_file="$3" port_file="$4"
    local pids=()
    local pid existing p already

    if [[ -f "$pid_file" ]]; then
        pid="$(cat "$pid_file" 2>/dev/null || true)"
        if is_project_process "$pid" "$kind"; then
            pids+=("$pid")
        elif [[ -n "$pid" ]]; then
            log "$name: PID 文件中的进程 $pid 不存在或不属于本项目，跳过（不会终止其他进程）"
        fi
    fi

    # 兜底：PID 文件丢失时，仅扫描属于当前项目目录的同类进程
    for p in /proc/[0-9]*; do
        p="${p#/proc/}"
        is_project_process "$p" "$kind" || continue
        already=0
        for existing in "${pids[@]:-}"; do
            if [[ "$existing" == "$p" ]]; then
                already=1
                break
            fi
        done
        if [[ "$already" == "0" ]]; then
            pids+=("$p")
        fi
    done

    if ((${#pids[@]} == 0)); then
        log "$name: 未运行"
        rm -f "$pid_file" "$port_file"
        return 0
    fi

    for pid in "${pids[@]}"; do
        log "停止 $name (PID $pid)..."
        terminate_pid "$pid" TERM
    done

    local i remaining
    for ((i = 0; i < 20; i++)); do
        remaining=0
        for pid in "${pids[@]}"; do
            if is_project_process "$pid" "$kind"; then
                remaining=1
            fi
        done
        ((remaining == 0)) && break
        sleep 0.5
    done

    for pid in "${pids[@]}"; do
        if is_project_process "$pid" "$kind"; then
            log "$name: 强制终止 PID $pid"
            terminate_pid "$pid" KILL
        fi
    done

    rm -f "$pid_file" "$port_file"
    log "$name: 已停止"
}

stop_service "前端" frontend "$FRONTEND_PID_FILE" "$FRONTEND_PORT_FILE"
stop_service "后端" backend "$BACKEND_PID_FILE" "$BACKEND_PORT_FILE"
