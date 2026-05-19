#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"
python -m pip install --no-cache-dir "setuptools-scm>=8.0" "cmake>=3.26.1"
MAX_JOBS=32 VLLM_TARGET_DEVICE="empty" python -m build --wheel --no-isolation --outdir "${OUT_DIR}"
