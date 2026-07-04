#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"
cann_lib_dir=/usr/local/Ascend/cann-${CANN_VERSION}/${CANN_ARCH_DIR}/lib64
if [ ! -e "${cann_lib_dir}/libopapi.so" ] && [ -e "${cann_lib_dir}/libopapi_oam.so" ]; then
    ln -s libopapi_oam.so "${cann_lib_dir}/libopapi.so"
fi
python setup.py bdist_wheel
cp dist/mindiesd-*.whl "${OUT_DIR}/"
