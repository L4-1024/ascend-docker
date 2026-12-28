#!/usr/bin/env bash
# software: torch, torchvision, torchaudio, torch_npu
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
            base="$(basename "$wheel")"
            if [[ "$base" != *"+cpu-"* ]]; then
                echo "ERROR: Refusing to install non-CPU PyTorch wheel in NPU Layer 5: $base" >&2
                exit 1
            fi
            cpu_torch_wheels+=("$wheel")
        fi
    done
done

if [ ${#cpu_torch_wheels[@]} -gt 0 ]; then
    uv pip install "${cpu_torch_wheels[@]}"
fi

# 收集 NPU 扩展 wheel 文件
npu_wheels=()
for pattern in torch_npu-*.whl; do
    for wheel in "${STAGE_DIR}"/${pattern}; do
        if [ -f "$wheel" ]; then
            npu_wheels+=("$wheel")
        fi
    done
done

if [ ${#npu_wheels[@]} -gt 0 ]; then
    uv pip install "${npu_wheels[@]}"
fi

# 构建期立即校验 torch / torchvision 为 CPU 构建且 ops.nms 可用，避免 CUDA wheel 污染流入下游层
OMP_NUM_THREADS="${OMP_NUM_THREADS:-1}" TORCH_DEVICE_BACKEND_AUTOLOAD=0 /opt/mamba/bin/python - <<'INNER_PY'
import torch, torchvision
assert "+cpu" in torch.__version__, f"Expected CPU torch, got {torch.__version__}"
assert "+cpu" in torchvision.__version__, f"Expected CPU torchvision, got {torchvision.__version__}"
assert hasattr(torchvision.ops, "nms"), "torchvision.ops.nms missing"
print(f"Verified CPU PyTorch stack: torch={torch.__version__}, torchvision={torchvision.__version__}")
INNER_PY

echo "=== Layer 5: CPU PyTorch + NPU extensions installation complete ==="
