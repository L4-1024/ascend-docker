#!/usr/bin/env bash
# software: memfabric-zbal, mooncake, vllm-ascend
# 先安装 memfabric-zbal / mooncake，再以 --no-deps 安装 vllm-ascend，
# 避免 uv 因 memfabric-zbal ABI 不匹配而拒绝解析 vllm-ascend 依赖。
set -euo pipefail

export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"
PYTHON_VERSION="${PYTHON_VERSION:?PYTHON_VERSION is required}"
exclude_file="${REQUIREMENTS_DIR}/npu-exclude.txt"

echo "=== Layer 7: Installing vLLM-Ascend ecosystem ==="

# --- 前置依赖: memfabric-zbal + mooncake ---
pre_wheels=()
for pattern in memfabric_zbal-*.whl mooncake_transfer_engine-*.whl; do
    for wheel in "${STAGE_DIR}"/${pattern}; do
        if [ -f "$wheel" ]; then
            pre_wheels+=("$wheel")
        fi
    done
done

if [ ${#pre_wheels[@]} -gt 0 ]; then
    uv pip install "${pre_wheels[@]}" --exclude "${exclude_file}" --no-cache-dir
fi

# --- vLLM-Ascend (依赖已在上方预装) ---
vllm_ascend_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name 'vllm_ascend-*.whl' | head -n 1 || true)
if [ -n "${vllm_ascend_wheel}" ]; then
    uv pip install "${vllm_ascend_wheel}" --no-deps --exclude "${exclude_file}" --no-cache-dir

    # vllm-ascend pow 兼容性补丁
    site_packages="$(python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
    pow_files="$(grep -RIl 'triton\.language\.extra\.ascend\.libdevice\.pow' "${site_packages}/vllm_ascend" || true)"
    if [ -n "${pow_files}" ]; then
        printf '%s\n' "${pow_files}" | xargs sed -i 's/triton\.language\.extra\.ascend\.libdevice\.pow/triton.language.extra.libdevice.pow/g'
    fi
fi

echo "=== Layer 7: vLLM-Ascend ecosystem installation complete ==="
