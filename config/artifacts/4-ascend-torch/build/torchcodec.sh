#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"
export I_CONFIRM_THIS_IS_NOT_A_LICENSE_VIOLATION=1
if [ "${TARGETARCH}" = "arm64" ]; then
    uv pip install torch==${TORCH_VERSION} pybind11 --no-cache-dir
    export CMAKE_PREFIX_PATH="$(python -c "import pybind11, pathlib; print(pathlib.Path(pybind11.__file__).resolve().parents[1])"):${CMAKE_PREFIX_PATH:-}"
    python -m pip wheel --no-build-isolation --no-deps -w "${OUT_DIR}" .
else
    python -m pip wheel --no-deps -w "${OUT_DIR}" torchcodec==${SOURCE_ARTIFACT_VERSION}
fi
test -f "${OUT_DIR}"/torchcodec-*.whl
