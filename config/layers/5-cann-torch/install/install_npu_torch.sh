#!/usr/bin/env bash
# software: torch, torchvision, torchaudio, torch_npu, torchvision_npu
# 安装 CPU PyTorch + NPU 扩展
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"

echo "=== Layer 5: Installing CPU PyTorch + NPU extensions ==="

# 收集 wheel 文件到数组，避免 glob 模式未展开的问题
cpu_torch_wheels=()
for pattern in torch-*.whl torchvision-*.whl torchaudio-*.whl; do
    for wheel in "${STAGE_DIR}"/${pattern}; do
        if [ -f "$wheel" ]; then
            cpu_torch_wheels+=("$wheel")
        fi
    done
done

if [ ${#cpu_torch_wheels[@]} -gt 0 ]; then
    uv pip install "${cpu_torch_wheels[@]}" --no-cache-dir
fi

# 收集 NPU 扩展 wheel 文件
npu_wheels=()
for pattern in torch_npu-*.whl torchvision_npu-*.whl; do
    for wheel in "${STAGE_DIR}"/${pattern}; do
        if [ -f "$wheel" ]; then
            npu_wheels+=("$wheel")
        fi
    done
done

if [ ${#npu_wheels[@]} -gt 0 ]; then
    uv pip install "${npu_wheels[@]}" --no-cache-dir
fi

uv cache clean

echo "=== Layer 5: CPU PyTorch + NPU extensions installation complete ==="
