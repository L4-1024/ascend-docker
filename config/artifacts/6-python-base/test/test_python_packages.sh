#!/usr/bin/env bash
# Layer 6 smoke test: general Python packages
set -euo pipefail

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

# multi-version packages
if [ -d "/opt/pip/multi-version" ]; then
    echo "✅ multi-version directory exists"
    ls /opt/pip/multi-version/ | head -5
else
    echo "⚠️  multi-version directory not found (may be empty)"
fi

echo "=== Layer 6: General Python packages OK ==="
