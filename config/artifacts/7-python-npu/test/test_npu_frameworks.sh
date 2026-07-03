#!/usr/bin/env bash
# Layer 7 smoke test: NPU inference frameworks
set -euo pipefail

PYTHON="/opt/mamba/envs/ascend-torch/bin/python"

echo "=== Layer 7: Testing NPU inference frameworks ==="

$PYTHON -c "
import importlib
packages = [
    'mindspeed',
    'mindiesd',
    'triton_ascend',
    'onnxruntime_cann',
    'sglang',
    'vllm',
    'vllm_ascend',
    'memfabric_zbal',
    'mooncake',
    'sgl_kernel_npu',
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

# pip check
echo "--- pip check ---"
$PYTHON -m pip check 2>&1 | head -10 || true

echo "=== Layer 7: NPU inference frameworks OK ==="
