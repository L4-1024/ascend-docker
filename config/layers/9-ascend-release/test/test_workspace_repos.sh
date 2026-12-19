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
PYTHON="/opt/mamba/bin/python"
$PYTHON -c "
import importlib.util
for pkg in ['device_adapter', 'ascend_test']:
    spec = importlib.util.find_spec(pkg)
    if spec is not None:
        print(f'✅ {pkg} importable')
    else:
        print(f'⚠️  {pkg}: not installed in site-packages')
"

if [ ${#failed[@]} -gt 0 ]; then
    echo "Failed repos: ${failed[*]}" >&2
    exit 1
fi

echo "=== Layer 8: Workspace repos OK ==="
