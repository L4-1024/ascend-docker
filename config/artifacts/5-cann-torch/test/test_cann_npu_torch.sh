#!/usr/bin/env bash
# Layer 5 smoke test: CANN + torch_npu
set -euo pipefail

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
    # npu-smi info -l 输出格式为缩进键值对: "	NPU ID                         : 0"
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
# Docker 镜像中 torch_npu 在 base 环境；宿主机可能在 conda 子环境中
find_python() {
    local base_python="/opt/mamba/bin/python"
    # 优先检查 base 环境
    if $base_python -c "import torch_npu" 2>/dev/null; then
        echo "$base_python"
        return
    fi
    # 搜索 conda 子环境
    for env in /opt/mamba/envs/*/bin/python; do
        if [ -x "$env" ] && $env -c "import torch_npu" 2>/dev/null; then
            echo "$env"
            return
        fi
    done
    # 回退到 base
    echo "$base_python"
}

PYTHON=$(find_python)
echo "Using Python: $PYTHON"

# torch_npu
# 过滤 CANN 内存分配器的 padding 警告（不影响功能）
$PYTHON -c "
import sys
failed = []

try:
    import torch
    print(f'✅ torch: {torch.__version__}')
except ImportError as e:
    print(f'❌ torch: {e}')
    failed.append('torch')

try:
    import torch_npu
    print(f'✅ torch_npu: {torch_npu.__version__}')
except ImportError as e:
    print(f'❌ torch_npu: {e}')
    failed.append('torch_npu')

if 'torch' not in failed and 'torch_npu' not in failed:
    import torch
    print(f'✅ NPU available: {torch.npu.is_available()}')
    if torch.npu.is_available():
        print(f'✅ NPU device count: {torch.npu.device_count()}')
        x = torch.randn(3, 4).npu()
        y = torch.randn(3, 4).npu()
        z = torch.mm(x, y.t())
        print(f'✅ NPU computation test passed: {z.shape}')
    else:
        print('⚠️  NPU not available (no device or driver)')

if failed:
    print(f'Failed imports: {failed}')
    sys.exit(1)
" 2> >(grep -v 'NPUCachingAllocator' >&2)

echo "=== Layer 5: CANN + NPU PyTorch OK ==="
