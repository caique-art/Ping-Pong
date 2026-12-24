#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

echo "=================================================="
echo "  Super Ping-Pong Tennis - Edição Reino Cogumelo"
echo "=================================================="

PY_BIN="python3"
if ! command -v "$PY_BIN" >/dev/null 2>&1; then
    echo "[ERRO] python3 não encontrado. Instale o Python 3.10+ primeiro."
    exit 1
fi

if [ -x ".venv/bin/python" ]; then
    PY_RUN=".venv/bin/python"
elif "$PY_BIN" -c "import pygame, cv2, numpy, mediapipe" >/dev/null 2>&1; then
    PY_RUN="$PY_BIN"
else
    echo "Configurando ambiente virtual (.venv) e instalando dependências..."
    "$PY_BIN" -m venv .venv
    .venv/bin/python -m pip install --upgrade pip
    .venv/bin/python -m pip install -r requirements.txt
    PY_RUN=".venv/bin/python"
fi

exec "$PY_RUN" main.py "$@"
