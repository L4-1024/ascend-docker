#!/usr/bin/env bash
# Layer 6 smoke test: general Python packages
set -euo pipefail

# 加载 CANN / ATB 运行时库路径（避免 torch 自动加载 torch_npu 时缺少 libhccl.so）
set +u
[ -f /usr/local/Ascend/ascend-toolkit/set_env.sh ] && source /usr/local/Ascend/ascend-toolkit/set_env.sh
[ -f /usr/local/Ascend/nnal/atb/set_env.sh ] && source /usr/local/Ascend/nnal/atb/set_env.sh
set -u

PYTHON="/opt/mamba/bin/python"

echo "=== Layer 6: Testing general Python packages ==="

$PYTHON -c "
import importlib
packages = [
    'torch', 'torchvision', 'torchaudio',
    'diffusers',
    'yunchang',
    'torchcodec',
    'audiotools',
    'vllm',
    'vllm_omni',
]
failed = []
for pkg in packages:
    try:
        mod = importlib.import_module(pkg)
        version = getattr(mod, '__version__', 'unknown')
        print(f'✅ {pkg}: {version}')
    except ImportError as e:
        print(f'❌ {pkg}: {e}')
        failed.append(pkg)

if failed:
    print(f'Failed packages: {failed}')
    exit(1)
"

# alternate (side-by-side) version packages
if [ -d "/opt/pip/alt-versions" ]; then
    echo "✅ alt-versions directory exists"
    ls /opt/pip/alt-versions/ | head -5
else
    echo "⚠️  alt-versions directory not found (may be empty)"
fi

echo "=== Layer 6: General Python packages OK ==="
