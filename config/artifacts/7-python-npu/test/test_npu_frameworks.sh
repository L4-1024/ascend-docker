#!/usr/bin/env bash
# Layer 7 smoke test: NPU inference frameworks
set -euo pipefail

PYTHON="/opt/mamba/bin/python"

echo "=== Layer 7: Testing NPU inference frameworks ==="

$PYTHON -c "
import importlib
packages = [
    # 01-mindspeed-training
    'mindspeed',
    'mindspeed_mm',
    # 02-npu-toolkit-base-deps
    'mindstudio_insight_jupyterlab',
    'triton_ascend',
    'onnxruntime_cann',
    'sglang_router',
    'ml_dtypes',
    'tb_graph_ascend',
    'mindstudio_probe',
    'msguard',
    'outlines_core',
    # 03-mooncake-transfer-engine
    'mooncake',
    # 04-memfabric-vllm-ascend
    'memfabric_zbal',
    'vllm_ascend',
    'arctic_inference',
    'quart',
    # 05-sglang-kernel-extension
    'sglang',
    'sgl_kernel_npu',
    'deep_ep',
    # 06-mindiesd-profiler-pipcheck
    'mindiesd',
    'ms_service_profiler',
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
