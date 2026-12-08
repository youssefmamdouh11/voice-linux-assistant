#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_DIR"

if [ -x "$REPO_DIR/venv/bin/python" ]; then
  PY="$REPO_DIR/venv/bin/python"
else
  PY="$(command -v python3 || command -v python)"
fi

exec "$PY" "$REPO_DIR/main.py" "$@"
