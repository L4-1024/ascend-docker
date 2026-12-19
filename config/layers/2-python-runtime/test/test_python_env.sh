#!/usr/bin/env bash
# Layer 2 smoke test: conda/mamba/python
set -euo pipefail

echo "=== Layer 2: Testing Python environment ==="

# conda
if command -v conda &>/dev/null; then
    echo "✅ conda: $(conda --version)"
else
    echo "❌ conda not found" >&2
    exit 1
fi

# mamba
if command -v mamba &>/dev/null; then
    echo "✅ mamba: $(mamba --version | head -1)"
else
    echo "❌ mamba not found" >&2
    exit 1
fi

# python in base mamba env
PYTHON="/opt/mamba/bin/python"
if [ -x "$PYTHON" ]; then
    echo "✅ python: $($PYTHON --version)"
else
    echo "❌ python not found at $PYTHON" >&2
    exit 1
fi

# verify default python/python3 resolve to mamba in login shell & system PATH
LOGIN_PY=$(bash -lc 'command -v python' 2>/dev/null || true)
if [ -n "$LOGIN_PY" ] && [ "$(readlink -f "$LOGIN_PY")" = "$(readlink -f "$PYTHON")" ]; then
    echo "✅ login shell python: $LOGIN_PY -> $($LOGIN_PY --version)"
else
    echo "❌ login shell python ($LOGIN_PY) does not resolve to $PYTHON" >&2
    exit 1
fi

echo "=== Layer 2: Python environment OK ==="
