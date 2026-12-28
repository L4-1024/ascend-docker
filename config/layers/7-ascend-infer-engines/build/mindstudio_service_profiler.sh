#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"
python -m pip install --no-cache-dir scikit-build-core ninja cmake setuptools wheel
python -m build --wheel --no-isolation --outdir "${OUT_DIR}"
cd ms_serviceparam_optimizer
python -m build --wheel --no-isolation --outdir "${OUT_DIR}"
cd ../plugins/optimizer/evalscopeplugin
python -m build --wheel --no-isolation --outdir "${OUT_DIR}"
