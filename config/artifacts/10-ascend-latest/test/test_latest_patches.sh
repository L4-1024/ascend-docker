#!/usr/bin/env bash
# Layer 10 smoke test: latest patches + pip freeze
set -euo pipefail

PYTHON="/opt/mamba/envs/ascend-torch/bin/python"

echo "=== Layer 10: Testing latest patches ==="

# pip check
echo "--- pip check ---"
$PYTHON -m pip check 2>&1 | head -10 || true

# pip freeze baseline exists
if [ -f "/opt/requirements/ascend-torch-base.txt" ]; then
    echo "✅ pip freeze baseline exists"
    echo "   baseline packages: $(wc -l < /opt/requirements/ascend-torch-base.txt)"
else
    echo "⚠️  pip freeze baseline not found"
fi

if [ -f "/opt/requirements/ascend-torch.txt" ]; then
    echo "✅ pip freeze final exists"
    echo "   final packages: $(wc -l < /opt/requirements/ascend-torch.txt)"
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
