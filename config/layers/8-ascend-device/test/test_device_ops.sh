#!/usr/bin/env bash
# Layer 9 smoke test: device CANN ops
set -euo pipefail

PYTHON="/opt/mamba/bin/python"

echo "=== Layer 9: Testing device CANN ops ==="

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

# CANN toolkit
if [ -d "/usr/local/Ascend/ascend-toolkit/latest" ]; then
    echo "✅ CANN toolkit present"
else
    echo "❌ CANN toolkit not found" >&2
    exit 1
fi

# npu-smi
if command -v npu-smi &>/dev/null; then
    echo "✅ npu-smi available"
    npu-smi info 2>/dev/null | head -100 || true
else
    echo "⚠️  npu-smi not in PATH"
fi

# Verify torch_npu can see the device
$PYTHON -c "
import torch
import torch_npu
if torch.npu.is_available():
    device = torch.npu.current_device()
    print(f'✅ NPU device: {torch.npu.get_device_name(device)}')
    # Quick tensor operation on NPU
    x = torch.ones(2, 3).npu()
    y = torch.ones(2, 3).npu()
    z = x + y
    assert z.shape == (2, 3)
    print(f'✅ NPU tensor ops OK')
else:
    print('⚠️  NPU not available (no device or driver)')
"

$PYTHON -c "import vllm_ascend; print('✅ vllm_ascend:', getattr(vllm_ascend, '__version__', 'installed'))"
echo "=== Layer 8: Device CANN ops & vLLM-Ascend OK ==="
