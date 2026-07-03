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

# python in ascend-torch env
PYTHON="/opt/mamba/envs/ascend-torch/bin/python"
if [ -x "$PYTHON" ]; then
    echo "✅ python: $($PYTHON --version)"
else
    echo "❌ python not found at $PYTHON" >&2
    exit 1
fi

echo "=== Layer 2: Python environment OK ==="
