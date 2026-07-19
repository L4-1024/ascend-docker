#!/usr/bin/env bash
# software: vllm, vllm_omni
# 安装 vLLM 推理引擎和 vLLM-Omni 多模态推理框架
set -euo pipefail

export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"
exclude_file="${REQUIREMENTS_DIR}/npu-exclude.txt"

echo "=== Layer 6: Installing vLLM and vLLM-Omni ==="

# --- vllm (带 [audio] extra，排除 vllm_ascend/vllm_omni) ---
vllm_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name 'vllm-*.whl' | grep -v 'vllm_ascend\|vllm_omni' | head -n 1 || true)
if [ -n "${vllm_wheel}" ]; then
    echo "Installing vllm: ${vllm_wheel}"
    uv pip install "${vllm_wheel}[audio]" --exclude "${exclude_file}" --no-cache-dir
    uv cache clean
fi

# --- vllm_omni ---
vllm_omni_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name 'vllm_omni-*.whl' | head -n 1 || true)
if [ -n "${vllm_omni_wheel}" ]; then
    echo "Installing vllm_omni: ${vllm_omni_wheel}"
    uv pip install "${vllm_omni_wheel}" --exclude "${exclude_file}" --no-cache-dir
    uv cache clean
fi

echo "=== Layer 6: vLLM and vLLM-Omni installation complete ==="
