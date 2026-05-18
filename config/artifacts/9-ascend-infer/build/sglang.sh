#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}/python"
rm -f pyproject.toml
mv pyproject_npu.toml pyproject.toml
python -m build --wheel --no-isolation --outdir "${OUT_DIR}"
