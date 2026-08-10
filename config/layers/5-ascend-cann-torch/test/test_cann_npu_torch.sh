#!/usr/bin/env bash
# Layer 5 smoke test: CANN toolkit + NNAL + torch_npu 安装验证
# 注意: CANN 9.0.0 起算子 kernel 拆分到设备算子包 (layer 9)，
# 本层不安装设备算子，因此不执行需要 kernel 的 NPU 计算。
set -euo pipefail

echo "=== Layer 5: Testing CANN + NPU PyTorch ==="

# Source CANN environment before any Python imports
# This ensures libhccl.so and other CANN libraries can find their dependencies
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
    echo "✅ CANN toolkit installed"
else
    echo "❌ CANN toolkit not found" >&2
    exit 1
fi

# NNAL (ATB)
if [ -d "/usr/local/Ascend/nnal/atb/latest" ]; then
    echo "✅ NNAL (ATB) installed"
else
    echo "❌ NNAL (ATB) not found" >&2
    exit 1
fi

# npu-smi
if command -v npu-smi &>/dev/null; then
    echo "✅ npu-smi available"
    FIRST_NPU_ID=$(npu-smi info -l 2>/dev/null | awk -F: '/NPU ID/{gsub(/[[:space:]]/, "", $2); print $2; exit}') || true
    if [ -n "$FIRST_NPU_ID" ]; then
        echo "✅ Detected NPU device ID: $FIRST_NPU_ID"
        npu-smi info -t board -i "$FIRST_NPU_ID" 2>/dev/null | head -5 || echo "⚠️  Failed to query NPU device $FIRST_NPU_ID"
    else
        echo "⚠️  No NPU device found"
    fi
else
    echo "⚠️  npu-smi not in PATH (may need source set_env.sh)"
fi

# 查找包含 torch_npu 的 Python 解释器
find_python() {
    local base_python="/opt/mamba/bin/python"
    if $base_python -c "import torch_npu" 2>/dev/null; then
        echo "$base_python"
        return
    fi
    for env in /opt/mamba/envs/*/bin/python; do
        if [ -x "$env" ] && $env -c "import torch_npu" 2>/dev/null; then
            echo "$env"
            return
        fi
    done
    echo "$base_python"
}

PYTHON=$(find_python)
echo "Using Python: $PYTHON"

# Python 包导入验证 + NPU 设备探测
# 过滤 CANN 内存分配器的 padding 警告（不影响功能）
$PYTHON -c "
import sys
failed = []

# --- torch 生态 ---
try:
    import torch
    print(f'✅ torch: {torch.__version__}')
except ImportError as e:
    print(f'❌ torch: {e}')
    failed.append('torch')

try:
    import torchvision
    print(f'✅ torchvision: {torchvision.__version__}')
except ImportError as e:
    print(f'❌ torchvision: {e}')
    failed.append('torchvision')

try:
    import torchaudio
    print(f'✅ torchaudio: {torchaudio.__version__}')
except ImportError as e:
    print(f'❌ torchaudio: {e}')
    failed.append('torchaudio')

try:
    import torch_npu
    print(f'✅ torch_npu: {torch_npu.__version__}')
except ImportError as e:
    print(f'❌ torch_npu: {e}')
    failed.append('torch_npu')

# --- NPU 设备探测 ---
if 'torch' not in failed and 'torch_npu' not in failed:
    import torch
    available = torch.npu.is_available()
    print(f'✅ NPU available: {available}')
    if available:
        count = torch.npu.device_count()
        print(f'✅ NPU device count: {count}')
        # 验证张量可以创建并移动到 NPU 设备（不涉及 kernel 执行）
        x = torch.randn(3, 4).npu()
        print(f'✅ NPU tensor created: shape={x.shape}, device={x.device}, dtype={x.dtype}')
    else:
        print('⚠️  NPU not available (no device or driver)')

if failed:
    print(f'Failed imports: {failed}')
    sys.exit(1)
" 2> >(grep -v 'NPUCachingAllocator' >&2)

echo "=== Layer 5: CANN + NPU PyTorch OK ==="
