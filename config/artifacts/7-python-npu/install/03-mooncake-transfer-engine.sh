#!/usr/bin/env bash
# software: mooncake (transfer engine)
# 安装 Mooncake 传输引擎，作为 vllm-ascend 等推理框架的前置依赖
set -euo pipefail

export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"
exclude_file="${REQUIREMENTS_DIR}/npu-exclude.txt"

echo "=== Layer 7: Installing Mooncake transfer engine ==="

# --- Mooncake transfer engine ---
mooncake_wheels=()
for wheel in "${STAGE_DIR}"/mooncake_transfer_engine-*.whl; do
    if [ -f "$wheel" ]; then
        mooncake_wheels+=("$wheel")
    fi
done

if [ ${#mooncake_wheels[@]} -gt 0 ]; then
    uv pip install "${mooncake_wheels[@]}" --exclude "${exclude_file}" --no-cache-dir
fi

echo "=== Layer 7: Mooncake transfer engine installation complete ==="
