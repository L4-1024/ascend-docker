#!/usr/bin/env bash
# Layer 7 smoke test: NPU inference frameworks
set -euo pipefail

PYTHON="/opt/mamba/bin/python"

echo "=== Layer 7: Testing NPU inference frameworks ==="

$PYTHON -c "
import importlib
import subprocess
import sys

# 包名到导入名的映射（如果不同）
IMPORT_MAP = {
    'triton_ascend': 'triton',
    'onnxruntime_cann': 'onnxruntime',
    'memfabric_zbal': 'zbal',
}

# 测试的包列表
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

def get_version_from_pip(package_name):
    \"\"\"从 pip 获取包版本\"\"\"
    try:
        result = subprocess.run(
            [sys.executable, '-m', 'pip', 'show', package_name],
            capture_output=True, text=True, timeout=5
        )
        for line in result.stdout.split('\n'):
            if line.startswith('Version:'):
                return line.split(':', 1)[1].strip()
    except:
        pass
    return None

failed = []
for pkg in packages:
    import_name = IMPORT_MAP.get(pkg, pkg)
    try:
        mod = importlib.import_module(import_name)
        # 尝试多种方式获取版本
        version = getattr(mod, '__version__', None)
        if not version or version == 'unknown':
            version = get_version_from_pip(pkg)
        if not version:
            version = 'installed'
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
