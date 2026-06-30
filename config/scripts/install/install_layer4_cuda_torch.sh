#!/usr/bin/env bash
# Layer 4: CUDA-Torch 安装脚本
# 从 /tmp/staging/ 安装 CUDA PyTorch 系列 wheel
set -euo pipefail

STAGING_DIR="${STAGING_DIR:-/tmp/staging}"

echo "=== Layer 4: Installing CUDA PyTorch from staging ==="

# 安装 CUDA PyTorch 核心包（从预下载的 wheel 文件直接安装）
uv pip install "${STAGING_DIR}"/torch-*.whl --no-deps --no-cache-dir
uv pip install "${STAGING_DIR}"/torchvision-*.whl --no-deps --no-cache-dir
uv pip install "${STAGING_DIR}"/torchaudio-*.whl --no-deps --no-cache-dir
uv cache clean

# 设置 CUDA 环境变量
echo "export PATH=/usr/local/cuda-13.0/bin:\$PATH" >> ~/.bashrc
echo "export LD_LIBRARY_PATH=/usr/local/cuda-13.0/lib64:\$LD_LIBRARY_PATH" >> ~/.bashrc

# 清理
rm -rf "${STAGING_DIR}"

echo "=== Layer 4: CUDA PyTorch installation complete ==="
