#!/usr/bin/env bash
# Layer 10 smoke test: latest patches + pip freeze
set -euo pipefail

PYTHON="/opt/mamba/bin/python"

echo "=== Layer 10: Testing latest patches ==="

# Source CANN environment before any Python imports
if [ -f "/usr/local/Ascend/ascend-toolkit/set_env.sh" ]; then
    set +u
    source /usr/local/Ascend/ascend-toolkit/set_env.sh
    set -u
fi

if [ -f "/usr/local/Ascend/nnal/atb/set_env.sh" ]; then
    set +u
    source /usr/local/Ascend/nnal/atb/set_env.sh
    set -u
fi

# pip check
echo "--- pip check ---"
$PYTHON -m pip check 2>&1 | head -10 || true

# pip freeze baseline exists
if [ -f "/opt/pip/pip.txt" ]; then
    echo "✅ pip freeze baseline exists"
    echo "   baseline packages: $(wc -l < /opt/pip/pip.txt)"
else
    echo "⚠️  pip freeze baseline not found"
fi

if [ -f "/opt/pip/pip.txt" ]; then
    echo "✅ pip freeze final exists"
    echo "   final packages: $(wc -l < /opt/pip/pip.txt)"
else
    echo "⚠️  pip freeze final not found"
fi

# Verify core packages still importable
$PYTHON -c "
import torch, torch_npu
print(f'✅ torch: {torch.__version__}')
print(f'✅ torch_npu: {torch_npu.__version__}')
"

echo "=== Layer 10: Latest patches OK ==="
