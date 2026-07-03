#!/usr/bin/env bash
set -euxo pipefail

export UV_PYTHON=/opt/mamba/bin/python

torch_npu_wheel=
if [ "${TARGETARCH}" = "amd64" ]; then
    torch_npu_suffix=x86_64
else
    torch_npu_suffix=aarch64
fi

for candidate in \
    /host_cache/torch_npu/${TORCH_NPU_VERSION}/${TARGETARCH}/torch_npu-*${torch_npu_suffix}.whl; do
    if [ -f "${candidate}" ]; then
        torch_npu_wheel="${candidate}"
        break
    fi
done

test -n "${torch_npu_wheel}"
uv pip install torch==${TORCH_VERSION} torchvision==${SOURCE_ARTIFACT_VERSION} PyYAML "${torch_npu_wheel}" --no-cache-dir

cd "${SOURCE_DIR}"
cann_lib_dir=/usr/local/Ascend/cann-${CANN_VERSION}/${CANN_ARCH_DIR}/lib64
if [ ! -e "${cann_lib_dir}/libhccl.so" ] && [ -e "${cann_lib_dir}/libhcomm.so" ]; then
    ln -s libhcomm.so "${cann_lib_dir}/libhccl.so"
fi
TORCH_DEVICE_BACKEND_AUTOLOAD=0 python setup.py bdist_wheel
cp dist/torchvision_npu*.whl "${OUT_DIR}/"
