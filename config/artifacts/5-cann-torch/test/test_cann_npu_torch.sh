#!/usr/bin/env bash
# Layer 5 smoke test: CANN + torch_npu
set -euo pipefail

PYTHON="/opt/mamba/envs/ascend-torch/bin/python"

echo "=== Layer 5: Testing CANN + NPU PyTorch ==="

# CANN toolkit
if [ -d "/usr/local/Ascend/ascend-toolkit/latest" ]; then
    echo "✅ CANN toolkit installed"
else
    echo "❌ CANN toolkit not found" >&2
    exit 1
fi

# npu-smi
if command -v npu-smi &>/dev/null; then
    echo "✅ npu-smi available"
    npu-smi info -t board -i 0 2>/dev/null | head -5 || echo "⚠️  No NPU device accessible"
else
    echo "⚠️  npu-smi not in PATH (may need source set_env.sh)"
fi

# torch_npu
$PYTHON -c "
import torch
import torch_npu
print(f'✅ torch: {torch.__version__}')
print(f'✅ torch_npu: {torch_npu.__version__}')
print(f'✅ NPU available: {torch.npu.is_available()}')
if torch.npu.is_available():
    print(f'✅ NPU device count: {torch.npu.device_count()}')
    # Simple computation test
    x = torch.randn(3, 4).npu()
    y = torch.randn(3, 4).npu()
    z = torch.mm(x, y.t())
    print(f'✅ NPU computation test passed: {z.shape}')
else:
    print('⚠️  NPU not available (no device or driver)')
"

echo "=== Layer 5: CANN + NPU PyTorch OK ==="
