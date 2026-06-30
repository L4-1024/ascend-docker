#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"

build_onnxruntime_cann() {
  ./build.sh --config Release --build_shared_lib --parallel --use_cann --build_wheel --allow_running_as_root --skip_tests --cmake_extra_defines onnxruntime_BUILD_UNIT_TESTS=OFF onnxruntime_BUILD_BENCHMARKS=OFF Python_NumPy_INCLUDE_DIR="$(python -c "import numpy; print(numpy.get_include())")"
}

build_onnxruntime_cann || {
  git submodule deinit -f --all || true
  git submodule sync --recursive || true
  build_onnxruntime_cann
}
cp build/Linux/Release/dist/onnxruntime_cann-*.whl "${OUT_DIR}/"
