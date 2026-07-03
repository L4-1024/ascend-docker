#!/usr/bin/env bash
# Layer 4 smoke test: CUDA PyTorch
set -euo pipefail

PYTHON="/opt/mamba/envs/ascend-torch/bin/python"

echo "=== Layer 4: Testing CUDA PyTorch ==="

$PYTHON -c "
import torch
print(f'✅ torch: {torch.__version__}')
print(f'✅ CUDA available: {torch.cuda.is_available()}')
if torch.cuda.is_available():
    print(f'✅ CUDA version: {torch.version.cuda}')
    print(f'✅ GPU count: {torch.cuda.device_count()}')
    print(f'✅ Current GPU: {torch.cuda.get_device_name(0)}')
else:
    print('❌ CUDA not available')
    exit(1)
"

echo "=== Layer 4: CUDA PyTorch OK ==="
