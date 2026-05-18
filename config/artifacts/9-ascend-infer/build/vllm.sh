#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"
MAX_JOBS=32 VLLM_TARGET_DEVICE="empty" python -m build --wheel --no-isolation --outdir "${OUT_DIR}"
