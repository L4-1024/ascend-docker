#!/usr/bin/env bash
# Layer 8 smoke test: workspace repos
set -euo pipefail

echo "=== Layer 8: Testing workspace repos ==="

WORKSPACE="${WORKSPACE:-/workspace}"

if [ ! -d "$WORKSPACE" ]; then
    echo "❌ $WORKSPACE does not exist" >&2
    exit 1
fi
echo "✅ workspace directory exists"

# Check key repos
repos=(
    "ascend-sact/ascend-test"
    "ascend-sact/efficient-ai-infrastructure"
    "ascend-sact/npu-adapter"
    "ascend-sact/ascend-registry"
    "ascend-sact/ascend-inference"
    "thirdparty/Wan2.2"
    "thirdparty/Qwen-Image"
    "thirdparty/msmodelslim"
)

failed=()
for repo in "${repos[@]}"; do
    if [ -d "$WORKSPACE/$repo" ]; then
        echo "✅ $repo"
    else
        echo "❌ $repo not found"
        failed+=("$repo")
    fi
done

# Check Python packages installed from repos
PYTHON="/opt/mamba/envs/ascend-torch/bin/python"
$PYTHON -c "
import importlib
for pkg in ['ascend_test', 'npu_adapter']:
    try:
        importlib.import_module(pkg)
        print(f'✅ {pkg} importable')
    except ImportError as e:
        print(f'❌ {pkg}: {e}')
"

if [ ${#failed[@]} -gt 0 ]; then
    echo "Failed repos: ${failed[*]}" >&2
    exit 1
fi

echo "=== Layer 8: Workspace repos OK ==="
