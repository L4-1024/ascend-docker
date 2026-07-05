#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"

# Redirect github.com submodule clones to gitcode.com mirrors (github git clone
# is throttled/unreachable from the build network). gitcode mirrors github
# owner/repo 1:1, so this works for onnxruntime's recursive submodules
# (onnx, libprotobuf-mutator, emsdk, ...).
git config --global url."https://gitcode.com/".insteadOf "https://github.com/"

build_onnxruntime_cann() {
  ./build.sh --config Release --build_shared_lib --parallel --use_cann --build_wheel --allow_running_as_root --skip_tests --compile_no_warning_as_error --cmake_extra_defines onnxruntime_BUILD_UNIT_TESTS=OFF onnxruntime_BUILD_BENCHMARKS=OFF Python_NumPy_INCLUDE_DIR="$(python -c "import numpy; print(numpy.get_include())")"
}

# onnxruntime's FetchContent downloads several deps (abseil, protobuf, re2, ...)
# as ZIP archives from github.com, which is flaky from this network. Each retry
# retains already-downloaded deps in _deps/ (FetchContent skips completed ones)
# and only re-attempts the failures, so a retry loop converges.
MAX_ATTEMPTS=8
attempt=1
until build_onnxruntime_cann; do
  echo "onnxruntime build attempt ${attempt}/${MAX_ATTEMPTS} failed, retrying in 5s..."
  [ "${attempt}" -ge "${MAX_ATTEMPTS}" ] && { echo "onnxruntime build failed after ${MAX_ATTEMPTS} attempts"; exit 1; }
  attempt=$((attempt + 1))
  sleep 5
done

cp build/Linux/Release/dist/onnxruntime_cann-*.whl "${OUT_DIR}/"
