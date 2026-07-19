#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"
python -m build --wheel --no-isolation --outdir "${OUT_DIR}"
