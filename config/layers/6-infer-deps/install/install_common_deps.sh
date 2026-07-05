#!/usr/bin/env bash
# software: torchcodec, yunchang, audiotools, diffusers
# 安装共享通用 Python 依赖到 mamba 主环境：先装 staging wheel，再装 all-layer.txt
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"

echo "=== Layer 6: Installing CPU PyTorch and common Python deps ==="

# --- 先安装 staging wheel（torchcodec, yunchang, audiotools, diffusers） ---
shopt -s nullglob
wheels=()
for pattern in torchcodec-*.whl yunchang-*.whl descript_audiotools-*.whl diffusers-*.whl; do
    for f in "${STAGE_DIR}/${pattern}"; do
        wheels+=("$f")
    done
done
shopt -u nullglob

if [ ${#wheels[@]} -gt 0 ]; then
    uv pip install "${wheels[@]}" --exclude "${REQUIREMENTS_DIR}/npu-exclude.txt" --no-cache-dir
    uv cache clean
fi

# --- 通用 Python 依赖 ---
uv pip install -r "${REQUIREMENTS_DIR}/all-layer.txt" \
    --exclude "${REQUIREMENTS_DIR}/npu-exclude.txt" \
    --prerelease=allow \
    --no-cache-dir
uv cache clean

echo "=== Layer 6: CPU PyTorch + common Python deps installation complete ==="
