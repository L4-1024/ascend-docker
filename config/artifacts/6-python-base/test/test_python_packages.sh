#!/usr/bin/env bash
# Layer 6 smoke test: general Python packages
set -euo pipefail

PYTHON="/opt/mamba/envs/ascend-torch/bin/python"

echo "=== Layer 6: Testing general Python packages ==="

$PYTHON -c "
import importlib
packages = [
    'torch', 'torchvision', 'torchaudio',
    'diffusers',
    'yunchang',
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

# torchcodec may need special handling
try:
    import torchcodec
    print(f'✅ torchcodec: {torchcodec.__version__}')
except ImportError:
    print('⚠️  torchcodec not importable (may need special runtime)')

if failed:
    print(f'Failed packages: {failed}')
    exit(1)
"

# multi-version packages
if [ -d "/workspace/pypi-multi-version" ]; then
    echo "✅ multi-version directory exists"
    ls /workspace/pypi-multi-version/ | head -5
else
    echo "⚠️  multi-version directory not found (may be empty)"
fi

echo "=== Layer 6: General Python packages OK ==="
