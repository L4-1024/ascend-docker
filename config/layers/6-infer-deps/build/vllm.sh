#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"
# Preserve exact release tag version before patching pyproject.toml/tools/build_rust.py
# so setuptools-scm does not bump 0.35.0 to 0.35.1.dev0+dirty (which breaks vllm_ascend.utils.vllm_version_is).
VLLM_TAG_VER="$(git describe --tags --exact-match 2>/dev/null || git describe --tags --abbrev=0 2>/dev/null || true)"
VLLM_TAG_VER="${VLLM_TAG_VER#v}"
if [ -n "${VLLM_TAG_VER}" ]; then
    export SETUPTOOLS_SCM_PRETEND_VERSION="${VLLM_TAG_VER}"
    export SETUPTOOLS_SCM_PRETEND_VERSION_FOR_VLLM="${VLLM_TAG_VER}"
fi
python -m pip install --no-cache-dir "setuptools-scm>=8.0" "cmake>=3.26.1" ninja "setuptools-rust>=1.9.0" wheel
# Downgrade setuptools to satisfy vllm's build-system.requires (<81.0.0)
python -m pip install --no-cache-dir 'setuptools<81.0.0,>=77.0.3'

# vllm v0.30.0 requires torch==2.13.0+cpu as a build dependency. The source-artifact
# base image (ascend-a2-ubuntu:v4.2) may carry a different torch version.
# Install torch 2.13.0 from the prepared CPU wheel cache if available, or from PyPI CPU index.
if ! python -c "import torch; assert torch.__version__.startswith('2.13.0')" 2>/dev/null; then
    python -m pip install --no-cache-dir torch==2.13.0+cpu --index-url https://download.pytorch.org/whl/cpu/ || \
    python -m pip install --no-cache-dir torch>=2.13.0+cpu --index-url https://download.pytorch.org/whl/cpu/
fi

# Completely remove build-system.requires section to avoid version conflicts
# This allows pip to use the already-installed packages without validation
python3 << 'PATCHEOF'
import re
with open('pyproject.toml', 'r') as f:
    content = f.read()

# Remove the entire [build-system] section
content = re.sub(r'\[build-system\].*?(?=\n\[|\Z)', '', content, flags=re.DOTALL)

with open('pyproject.toml', 'w') as f:
    f.write(content)

print("Removed [build-system] section from pyproject.toml")
PATCHEOF

# vllm wheel build with VLLM_TARGET_DEVICE=empty skips GPU kernel compilation.
# Use pip wheel instead of python -m build to avoid strict dependency validation.
# Disable torch device backend auto-loading to avoid torch_npu import errors
# during build (the NPU driver is not available in the build container).
# Skip optional Rust extensions when VLLM_TARGET_DEVICE=empty so the wheel stays pure-Python (py3-none-any)
if [ -f tools/build_rust.py ]; then
python3 << 'RUSTPATCH'
from pathlib import Path
p = Path("tools/build_rust.py")
txt = p.read_text()
txt = txt.replace(
    "def rust_extensions(*, optional: bool = False) -> list[RustExtension]:",
    "def rust_extensions(*, optional: bool = False) -> list[RustExtension]:\n    return []\n",
)
p.write_text(txt)
print("Disabled optional rust_extensions in tools/build_rust.py")
RUSTPATCH
fi

MAX_JOBS=32 VLLM_TARGET_DEVICE="empty" TORCH_DEVICE_BACKEND_AUTOLOAD=0 python -m pip wheel --no-deps --no-build-isolation --wheel-dir "${OUT_DIR}" .

# VLLM_TARGET_DEVICE=empty produces a pure-python wheel (no C/rust extensions:
# ext_modules=[] and the rust frontend is optional/skipped). vllm's setup.py
# still tags it with the build host platform (e.g. linux_x86_64), which makes uv
# reject it on the other arch (arm64). Retag to py3-none-any so the single
# project_bound wheel installs on both amd64 and arm64.
python -m wheel tags --python-tag py3 --abi-tag none --platform-tag any --remove "${OUT_DIR}"/vllm-*.whl
