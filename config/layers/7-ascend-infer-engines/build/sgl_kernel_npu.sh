#!/usr/bin/env bash
set -euxo pipefail

source /usr/local/Ascend/ascend-toolkit/set_env.sh
python -m pip install --no-cache-dir pybind11 "cmake>=3.26" ninja
cd "${SOURCE_DIR}"
sed -i "s#add_compile_options(-hno-unused-parameter -lno-unused-function -Wunused-value -Wcast-align)#add_compile_options( -lno-unused-function -Wunused-value -Wcast-align)#g" CMakeLists.txt
bash build.sh -a deepep2
bash build.sh -a kernels
cp output/deep_ep*.whl "${OUT_DIR}/"
cp output/sgl_kernel_npu*.whl "${OUT_DIR}/"
