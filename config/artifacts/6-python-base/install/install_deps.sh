#!/usr/bin/env bash
# software: torchcodec, yunchang, audiotools, diffusers
# 先安装 staging wheel，再安装通用 Python 依赖 (all-layer.txt)
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"

echo "=== Layer 6: Installing CPU PyTorch and general Python deps ==="

# --- 先安装 staging wheel（torchcodec, yunchang, audiotools, diffusers） ---
for whl in torchcodec-*.whl yunchang-*.whl descript_audiotools-*.whl diffusers-*.whl; do
    if compgen -G "${STAGE_DIR}/${whl}" > /dev/null; then
        uv pip install "${STAGE_DIR}/${whl}" --no-cache-dir
    fi
done
uv cache clean

# --- 通用 Python 依赖 ---
uv pip install -r "${REQUIREMENTS_DIR}/all-layer.txt" \
    --exclude "${REQUIREMENTS_DIR}/exclude.txt" \
    --prerelease=allow \
    --no-cache-dir
uv cache clean

echo "=== Layer 6: CPU PyTorch + general Python deps installation complete ==="
