#!/usr/bin/env bash
# software: torch_cuda, torchvision_cuda, torchaudio_cuda
# 安装 CUDA PyTorch 系列 wheel + 设置 CUDA 环境变量
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"

echo "=== Layer 4: Installing CUDA PyTorch from stage ==="

# 设置 CUDA 环境变量
echo "export PATH=/usr/local/cuda-13.0/bin:\$PATH" >> ~/.bashrc
echo "export LD_LIBRARY_PATH=/usr/local/cuda-13.0/lib64:\$LD_LIBRARY_PATH" >> ~/.bashrc

# 收集 wheel 文件到数组，避免 glob 模式未展开的问题
torch_wheels=()
for pattern in torch-*.whl torchvision-*.whl torchaudio-*.whl; do
    for wheel in "${STAGE_DIR}"/${pattern}; do
        if [ -f "$wheel" ]; then
            torch_wheels+=("$wheel")
        fi
    done
done

if [ ${#torch_wheels[@]} -gt 0 ]; then
    uv pip install "${torch_wheels[@]}" --no-deps --no-cache-dir
fi
uv cache clean

# 清理（bind mount 只读挂载时跳过）
if [ -w "${STAGE_DIR}" ] && ! mountpoint -q "${STAGE_DIR}" 2>/dev/null; then
    rm -rf "${STAGE_DIR}"
fi

echo "=== Layer 4: CUDA PyTorch installation complete ==="
