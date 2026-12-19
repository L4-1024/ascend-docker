#!/usr/bin/env bash
# vllm-omni source wheel build.
#
# vllm-omni is a pure Python package with a setup.py that dynamically resolves
# platform-specific dependencies. We build the wheel from source so the infer
# Dockerfile only needs a local install without network dependency resolution.
set -euxo pipefail

cd "${SOURCE_DIR}"

# setuptools-scm may be required for version inference.
python -m pip install --no-cache-dir "setuptools>=77.0.3,<81.0.0" wheel "setuptools-scm>=8.0"

# Build the wheel. setup.py reads VERSION env var (defaults to 0.1.0); use the
# artifact version tag without the leading 'v'.
export VERSION="${SOURCE_ARTIFACT_VERSION#v}"

TORCH_DEVICE_BACKEND_AUTOLOAD=0 python setup.py bdist_wheel

wheel_path="$(find dist -maxdepth 1 -name 'vllm_omni-*.whl' | head -n 1)"
test -n "${wheel_path}"
cp -v "${wheel_path}" "${OUT_DIR}/"
