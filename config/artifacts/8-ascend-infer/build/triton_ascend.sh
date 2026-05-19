#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}/python"
apt-get update
apt-get install -y --no-install-recommends zlib1g-dev libzstd-dev libxml2-dev ccache
rm -rf /var/lib/apt/lists/*
python -m pip install --no-cache-dir auditwheel ninja pybind11 wheel
if [ -z "${MAX_JOBS:-}" ]; then
  if [ "${TARGETARCH:-}" = "arm64" ]; then
    export MAX_JOBS=2
  else
    export MAX_JOBS=4
  fi
fi

# triton-ascend v3.2.1 declares the generic createMemAccOp member template as
# deleted, then defines explicit specializations for the supported access ops.
# GCC on arm64 diagnoses calls through the deleted primary before selecting the
# specialization, so keep the primary only as an undefined fallback.
sed -i 's/Args &&...args) const = delete;/Args \&\&...args) const;/' \
  "${SOURCE_DIR}/third_party/ascend/include/TritonToUnstructure/UnstructureConversionPass.h"

TRITON_BUILD_WITH_CLANG_LLD=false \
TRITON_BUILD_PROTON=OFF \
TRITON_WHEEL_VERSION_SUFFIX= \
IS_MANYLINUX=False \
MAX_JOBS="${MAX_JOBS}" \
python setup.py bdist_wheel
cp dist/triton_ascend-*.whl "${OUT_DIR}/"
