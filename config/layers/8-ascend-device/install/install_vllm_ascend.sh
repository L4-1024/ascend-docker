#!/usr/bin/env bash
# software: vllm_ascend (device_bound: A2/A3/A5 各自安装匹配设备算子的 wheel)
set -euo pipefail

export UV_PYTHON=/opt/mamba/bin/python
STAGE_DIR="${STAGE_DIR:-/tmp/stage}"

echo "=== Layer 8: Installing device-specific vLLM-Ascend ==="

vllm_ascend_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name "vllm_ascend-*.whl" | head -n 1 || true)
if [ -z "${vllm_ascend_wheel}" ]; then
    echo "ERROR: vllm_ascend wheel not found in ${STAGE_DIR}" >&2
    exit 1
fi

uv pip install "${vllm_ascend_wheel}" --no-deps

# vllm-ascend pow 兼容性补丁
site_packages="$(/opt/mamba/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
pow_files="$(grep -RIl 'triton\.language\.extra\.ascend\.libdevice\.pow' "${site_packages}/vllm_ascend" || true)"
if [ -n "${pow_files}" ]; then
    printf "%s
" "${pow_files}" | xargs sed -i 's/triton\.language\.extra\.ascend\.libdevice\.pow/triton.language.extra.libdevice.pow/g'
fi

echo "=== Layer 8: vLLM-Ascend installation complete ==="
