#!/usr/bin/env bash
# software: torch_cuda, torchvision_cuda, torchaudio_cuda
# 安装 CUDA PyTorch 系列 wheel + 设置 CUDA 环境变量
set -euo pipefail

# Activate conda base environment for uv pip
source /opt/mamba/etc/profile.d/conda.sh && conda activate base

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"

echo "=== Layer 4: Installing CUDA PyTorch from stage ==="

# 设置 CUDA 环境变量
echo "export PATH=/usr/local/cuda-13.0/bin:\$PATH" >> ~/.bashrc
echo "export LD_LIBRARY_PATH=/usr/local/cuda-13.0/lib64:\$LD_LIBRARY_PATH" >> ~/.bashrc

# 安装 CUDA PyTorch 核心包（从预下载的 wheel 文件直接安装）
uv pip install "${STAGE_DIR}"/torch-*.whl --no-deps --no-cache-dir
uv pip install "${STAGE_DIR}"/torchvision-*.whl --no-deps --no-cache-dir
uv pip install "${STAGE_DIR}"/torchaudio-*.whl --no-deps --no-cache-dir
uv cache clean

# 清理
rm -rf "${STAGE_DIR}"

echo "=== Layer 4: CUDA PyTorch installation complete ==="
