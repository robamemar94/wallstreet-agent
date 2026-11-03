#!/usr/bin/env bash
# Arranca Alpha-Flow en local (http://127.0.0.1:8000) con recarga y log en esta terminal.
cd "$(dirname "$0")" || exit 1
fuser -k 8000/tcp 2>/dev/null && sleep 1   # libera el puerto si queda algo vivo
exec uv run uvicorn main:app --reload
