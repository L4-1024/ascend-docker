#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}/python"
rm -f pyproject.toml
mv pyproject_npu.toml pyproject.toml
python -m pip install --no-cache-dir "setuptools-scm>=8.0" build wheel
python -m build --wheel --no-isolation --outdir "${OUT_DIR}"
