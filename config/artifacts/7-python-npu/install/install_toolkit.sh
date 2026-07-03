#!/usr/bin/env bash
# software: mindstudio_jupyter, onnxruntime_cann, triton_ascend, mooncake (native libs)
# 安装 NPU 工具包 wheel + 推理引擎基础依赖 (infer.txt) + Mooncake native libraries
set -euo pipefail

# Activate conda base environment for uv pip
source /opt/mamba/etc/profile.d/conda.sh && conda activate base

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-/tmp/requirements}"

echo "=== Layer 7: Installing NPU toolkit and inference base deps ==="

# --- NPU 工具包 ---
for whl in mindstudio_insight_jupyterlab-*.whl onnxruntime_cann-*.whl triton_ascend-*.whl; do
    if compgen -G "${STAGE_DIR}/${whl}" > /dev/null; then
        uv pip install "${STAGE_DIR}/${whl}" \
            --exclude "${REQUIREMENTS_DIR}/exclude.txt" --no-cache-dir
    fi
done
uv cache clean

# --- 推理引擎基础依赖 ---
uv pip install -r "${REQUIREMENTS_DIR}/infer.txt" \
    --exclude "${REQUIREMENTS_DIR}/exclude.txt"
uv cache clean

# --- Mooncake native libraries ---
mooncake_tarball=$(find "${STAGE_DIR}" -maxdepth 1 -name 'mooncake-native-*.tar.gz' | head -n 1)
if [ -n "${mooncake_tarball}" ] && [ -s "${mooncake_tarball}" ]; then
    file_count=$(tar -tzf "${mooncake_tarball}" 2>/dev/null | grep -cv '^\./\?$' || true)
    if [ "${file_count}" -gt 0 ]; then
        echo "Installing mooncake native libraries (${file_count} files)"
        tar -xzf "${mooncake_tarball}" -C /usr/local
        ldconfig
    fi
fi

echo "=== Layer 7: NPU toolkit + inference base deps installation complete ==="
