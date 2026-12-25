#!/usr/bin/env bash
# ============================================================
#  ECIMS 一键启动脚本（Linux / macOS）
#  用法：./start.sh [serve.py 参数]
# ============================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT="$ROOT/ECIMS"

cd "$ROOT"

# ---------- 1. 选择 Python 解释器 ----------
PY=""
if [[ -n "${ECIMS_PYTHON:-}" ]]; then
    PY="$ECIMS_PYTHON"
elif [[ -x "$ROOT/.venv/bin/python" ]]; then
    PY="$ROOT/.venv/bin/python"
elif [[ -x "$ROOT/venv/bin/python" ]]; then
    PY="$ROOT/venv/bin/python"
elif [[ -x "$ROOT/django/bin/python" ]]; then
    PY="$ROOT/django/bin/python"
else
    if command -v python3 >/dev/null 2>&1; then
        BASE_PY="$(command -v python3)"
    elif command -v python >/dev/null 2>&1; then
        BASE_PY="$(command -v python)"
    else
        echo "[ECIMS] 未找到 Python，请先安装 Python 3.11。" >&2
        exit 1
    fi
    echo "[ECIMS] 未找到虚拟环境，正在创建 .venv ..."
    "$BASE_PY" -m venv "$ROOT/.venv"
    PY="$ROOT/.venv/bin/python"
fi

echo "[ECIMS] 使用 Python: $PY"

# 生产环境未显式提供 SECRET_KEY 时，生成并持久化到项目根目录（仅当前用户可读）
if [[ -z "${ECIMS_SECRET_KEY:-}" ]]; then
    SECRET_FILE="$ROOT/.ecims_secret_key"
    if [[ -f "$SECRET_FILE" ]]; then
        ECIMS_SECRET_KEY="$(cat "$SECRET_FILE")"
    else
        ECIMS_SECRET_KEY="$("$PY" -c 'import secrets; print(secrets.token_urlsafe(50))')"
        printf '%s' "$ECIMS_SECRET_KEY" > "$SECRET_FILE"
        chmod 600 "$SECRET_FILE"
        echo "[ECIMS] 已生成随机 SECRET_KEY，保存到 $SECRET_FILE"
    fi
    export ECIMS_SECRET_KEY
fi

# ---------- 2. 检查并安装依赖 ----------
if ! "$PY" -c "import django, allow_cidr, jinja2, openpyxl, PIL, waitress, hypercorn" >/dev/null 2>&1; then
    echo "[ECIMS] 检测到依赖缺失，正在安装 requirements.txt ..."
    if ! "$PY" -m pip install -r "$ROOT/requirements.txt"; then
        echo "[ECIMS] 依赖安装失败，请检查网络或手动安装。" >&2
        exit 1
    fi
fi

# ---------- 3. 应用数据库迁移 ----------
cd "$PROJECT"
if [[ "${ECIMS_SKIP_MIGRATE:-0}" != "1" ]]; then
    echo "[ECIMS] 正在应用数据库迁移 ..."
    "$PY" manage.py migrate --noinput
fi

# ---------- 4. 检查 HTTPS 证书 ----------
CERT_ARGS=()
if [[ -z "${ECIMS_CERTFILE:-}" && -z "${ECIMS_KEYFILE:-}" ]]; then
    if [[ -f "$PROJECT/certs/ecims.crt" && -f "$PROJECT/certs/ecims.key" ]]; then
        CERT_ARGS=(--certfile certs/ecims.crt --keyfile certs/ecims.key)
        echo "[ECIMS] 检测到 certs/ecims.crt 与 certs/ecims.key，将启用 HTTPS。"
    fi
fi

# ---------- 5. 启动服务 ----------
echo "[ECIMS] 启动服务（按 Ctrl+C 停止）..."
exec "$PY" serve.py "${CERT_ARGS[@]}" "$@"
