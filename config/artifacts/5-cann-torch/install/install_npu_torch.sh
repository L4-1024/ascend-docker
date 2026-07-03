#!/usr/bin/env bash
# software: torch, torchvision, torchaudio, torch_npu, torchvision_npu
# 安装 CPU PyTorch + NPU 扩展
set -euo pipefail

# Activate conda base environment for uv pip
source /opt/mamba/etc/profile.d/conda.sh && conda activate base

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"

echo "=== Layer 5: Installing CPU PyTorch + NPU extensions ==="

# --- CPU PyTorch 基础 ---
uv pip install "${STAGE_DIR}"/torch-*.whl --no-deps --no-cache-dir
uv pip install "${STAGE_DIR}"/torchvision-*.whl --no-deps --no-cache-dir
uv pip install "${STAGE_DIR}"/torchaudio-*.whl --no-deps --no-cache-dir

# --- NPU 扩展 ---
uv pip install "${STAGE_DIR}"/torch_npu-*.whl --no-deps --no-cache-dir
uv pip install "${STAGE_DIR}"/torchvision_npu-*.whl --no-cache-dir
uv cache clean

# 清理
rm -rf "${STAGE_DIR}"

echo "=== Layer 5: CPU PyTorch + NPU extensions installation complete ==="
