#!/usr/bin/env bash
# software: torchcodec, yunchang, audiotools, diffusers
# 预装 stage wheel + 通用 Python 依赖 (all-layer.txt) + audiotools/diffusers wheel
set -euo pipefail

# Activate conda base environment for uv pip
source /opt/mamba/etc/profile.d/conda.sh && conda activate base

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-/tmp/requirements}"

echo "=== Layer 6: Installing CPU PyTorch and general Python deps ==="

# --- 预安装源码构建的包（避免 all-layer.txt 从 PyPI 安装时版本冲突） ---
for whl in torchcodec-*.whl yunchang-*.whl; do
    if compgen -G "${STAGE_DIR}/${whl}" > /dev/null; then
        uv pip install "${STAGE_DIR}/${whl}" --no-deps --no-cache-dir
    fi
done
uv cache clean

# --- 通用 Python 依赖 ---
uv pip install -r "${REQUIREMENTS_DIR}/all-layer.txt" \
    --exclude "${REQUIREMENTS_DIR}/exclude.txt" \
    --prerelease=allow \
    --no-cache-dir
uv cache clean

# --- 通用 Python 包（从 wheel 安装） ---
for whl in descript_audiotools-*.whl diffusers-*.whl; do
    if compgen -G "${STAGE_DIR}/${whl}" > /dev/null; then
        uv pip install "${STAGE_DIR}/${whl}" \
            --exclude "${REQUIREMENTS_DIR}/exclude.txt" --no-cache-dir
    fi
done
uv cache clean

echo "=== Layer 6: CPU PyTorch + general Python deps installation complete ==="
