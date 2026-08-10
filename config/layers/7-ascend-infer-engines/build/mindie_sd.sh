#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"
cann_lib_dir=/usr/local/Ascend/cann-${CANN_VERSION}/${CANN_ARCH_DIR}/lib64
if [ ! -e "${cann_lib_dir}/libopapi.so" ] && [ -e "${cann_lib_dir}/libopapi_oam.so" ]; then
    ln -s libopapi_oam.so "${cann_lib_dir}/libopapi.so"
fi
pip install build wheel
python -m build --wheel --no-isolation

cp dist/mindiesd-*.whl "${OUT_DIR}/"
