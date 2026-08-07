#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"
python -m pip install --no-cache-dir "setuptools-scm>=8.0" "cmake>=3.26.1" ninja "setuptools-rust>=1.9.0"

# vllm v0.24.0 requires torch==2.13.0 as a build dependency. The source-artifact
# base image (ascend-a2-ubuntu:v3.7) may carry a different torch version.
# Install torch 2.13.0 from the prepared CPU wheel cache if available, or from PyPI CPU index.
if ! python -c "import torch; assert torch.__version__.startswith('2.13.0')" 2>/dev/null; then
    python -m pip install --no-cache-dir torch==2.13.0 --index-url https://download.pytorch.org/whl/cpu/ || \
    python -m pip install --no-cache-dir torch>=2.13.0 --index-url https://download.pytorch.org/whl/cpu/
fi

# Patch pyproject.toml build-system requires to relax the exact torch pin
# in case the installed patch version differs slightly.
sed -i 's/torch==2\.13\.0/torch>=2.13.0/g' pyproject.toml 2>/dev/null || \
sed -i 's/"torch==[^"]*"/"torch>=2.13.0"/g' pyproject.toml 2>/dev/null || true

# vllm wheel build with VLLM_TARGET_DEVICE=empty skips GPU kernel compilation.
# Use --no-isolation so it reuses the base image's torch and build tools.
# Disable torch device backend auto-loading to avoid torch_npu import errors
# during build (the NPU driver is not available in the build container).
MAX_JOBS=32 VLLM_TARGET_DEVICE="empty" TORCH_DEVICE_BACKEND_AUTOLOAD=0 python -m build --wheel --no-isolation --outdir "${OUT_DIR}"

# VLLM_TARGET_DEVICE=empty produces a pure-python wheel (no C/rust extensions:
# ext_modules=[] and the rust frontend is optional/skipped). vllm's setup.py
# still tags it with the build host platform (e.g. linux_x86_64), which makes uv
# reject it on the other arch (arm64). Retag to py3-none-any so the single
# project_bound wheel installs on both amd64 and arm64.
python -m wheel tags --python-tag py3 --abi-tag none --platform-tag any --remove "${OUT_DIR}"/vllm-*.whl
