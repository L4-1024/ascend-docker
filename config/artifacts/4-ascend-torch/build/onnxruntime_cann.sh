#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"
./build.sh --config Release --build_shared_lib --parallel --use_cann --build_wheel --allow_running_as_root --skip_tests --cmake_extra_defines onnxruntime_BUILD_UNIT_TESTS=OFF onnxruntime_BUILD_BENCHMARKS=OFF Python_NumPy_INCLUDE_DIR="$(python -c "import numpy; print(numpy.get_include())")"
cp build/Linux/Release/dist/onnxruntime_cann-*.whl "${OUT_DIR}/"
