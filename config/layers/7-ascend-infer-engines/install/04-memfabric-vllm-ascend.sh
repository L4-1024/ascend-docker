#!/usr/bin/env bash
# software: memfabric-zbal (vllm-ascend wheel 已迁移至 Layer 8 设备层安装)
set -euo pipefail

export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"
exclude_file="${REQUIREMENTS_DIR}/npu-exclude.txt"

echo "=== Layer 7: Installing memfabric-zbal & vLLM-Ascend common deps ==="

# --- 前置依赖: memfabric-zbal ---
memfabric_wheels=()
for wheel in "${STAGE_DIR}"/memfabric_zbal-*.whl; do
    if [ -f "$wheel" ]; then
        memfabric_wheels+=("$wheel")
    fi
done

if [ ${#memfabric_wheels[@]} -gt 0 ]; then
    uv pip install "${memfabric_wheels[@]}" --exclude "${exclude_file}"
fi

# --- vLLM-Ascend 通用依赖（与设备无关，保留在共享 Layer 7） ---
if [ -f "${REQUIREMENTS_DIR}/04-memfabric-vllm-ascend.txt" ]; then
    uv pip install -r "${REQUIREMENTS_DIR}/04-memfabric-vllm-ascend.txt" --exclude "${exclude_file}"
fi

echo "=== Layer 7: memfabric-zbal & vLLM-Ascend common deps complete ==="
