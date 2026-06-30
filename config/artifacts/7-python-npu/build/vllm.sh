#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"
python -m pip install --no-cache-dir "setuptools-scm>=8.0" "cmake>=3.26.1" ninja

# vllm v0.20.2 requires torch==2.11.0 as a build dependency. The source-artifact
# base image (ascend-a2-ubuntu:v3.7) may carry a different torch version.
# Install torch 2.11.0 from the prepared CPU wheel cache if available, or from PyPI CPU index.
if ! python -c "import torch; assert torch.__version__.startswith('2.11.0')" 2>/dev/null; then
    python -m pip install --no-cache-dir torch==2.11.0 --index-url https://download.pytorch.org/whl/cpu/ || \
    python -m pip install --no-cache-dir torch>=2.10.0 --index-url https://download.pytorch.org/whl/cpu/
fi

# Patch pyproject.toml build-system requires to relax the exact torch pin
# in case the installed patch version differs slightly.
sed -i 's/torch==2\.11\.0/torch>=2.10.0/g' pyproject.toml 2>/dev/null || \
sed -i 's/"torch==[^"]*"/"torch>=2.10.0"/g' pyproject.toml 2>/dev/null || true

# vllm wheel build with VLLM_TARGET_DEVICE=empty skips GPU kernel compilation.
# Use --no-isolation so it reuses the base image's torch and build tools.
# Disable torch device backend auto-loading to avoid torch_npu import errors
# during build (the NPU driver is not available in the build container).
MAX_JOBS=32 VLLM_TARGET_DEVICE="empty" TORCH_DEVICE_BACKEND_AUTOLOAD=0 python -m build --wheel --no-isolation --outdir "${OUT_DIR}"
