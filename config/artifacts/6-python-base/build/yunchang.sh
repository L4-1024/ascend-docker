#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"
python -m pip wheel --no-deps -w "${OUT_DIR}" .
