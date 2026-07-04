#!/usr/bin/env bash
# software: mindstudio_jupyter, onnxruntime_cann, triton_ascend, mooncake (native libs)
# 安装 NPU 工具包 wheel + 推理引擎基础依赖 (infer.txt) + Mooncake native libraries
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"

echo "=== Layer 7: Installing NPU toolkit and inference base deps ==="

# --- NPU 工具包 ---
# 使用 find 收集所有匹配的 wheel 文件
toolkit_wheels=()
for pattern in mindstudio_insight_jupyterlab-*.whl onnxruntime_cann-*.whl triton_ascend-*.whl; do
    while IFS= read -r -d '' wheel; do
        toolkit_wheels+=("$wheel")
    done < <(find "${STAGE_DIR}" -maxdepth 1 -name "$pattern" -print0 2>/dev/null)
done

if [ ${#toolkit_wheels[@]} -gt 0 ]; then
    uv pip install "${toolkit_wheels[@]}" \
        --exclude "${REQUIREMENTS_DIR}/exclude.txt" --no-cache-dir
fi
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
