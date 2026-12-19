#!/usr/bin/env bash
# Standardized NPU smoke verification + FP16 MatMul micro-benchmark.
set -euo pipefail

PY="${PYTHON_BIN:-/opt/mamba/bin/python}"
export PATH="$(dirname "${PY}"):${PATH}"

echo "=== 1. Running runtime-npu verification gate ==="
if [[ -x /usr/local/bin/verify-ascend-image ]]; then
  /usr/local/bin/verify-ascend-image --mode runtime-npu
else
  "${PY}" /opt/smoke-tests/verify_image.py --mode runtime-npu
fi

echo "=== 2. Running FP16 MatMul micro-benchmark (4096x4096, 20 iters) ==="
"${PY}" - << 'PY'
import time
import torch
import torch_npu  # noqa: F401

device = "npu:0"
n = 4096
iters = 20
a = torch.randn((n, n), device=device, dtype=torch.float16)
b = torch.randn((n, n), device=device, dtype=torch.float16)

# Warmup
for _ in range(5):
    _ = torch.matmul(a, b)
torch.npu.synchronize()

t0 = time.perf_counter()
for _ in range(iters):
    c = torch.matmul(a, b)
torch.npu.synchronize()
dt = time.perf_counter() - t0

flops = 2.0 * (n ** 3) * iters
tflops = flops / dt / 1e12
print(f"FP16 MatMul {n}x{n}: avg={(dt/iters)*1000:.2f} ms/iter, throughput={tflops:.2f} TFLOPS, out={tuple(c.shape)}")
PY
