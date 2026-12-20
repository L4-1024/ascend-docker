#!/usr/bin/env bash
set -euxo pipefail

export UV_PYTHON=/opt/mamba/bin/python

# Find torch_npu wheel from host cache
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

# Find torchvision wheel from host cache (CPU version)
torchvision_wheel=
for candidate in /host_cache/torchvision/${TORCHVISION_VERSION}/${TARGETARCH}/torchvision-*+cpu-*${torch_npu_suffix}.whl; do
    if [ -f "${candidate}" ]; then
        torchvision_wheel="${candidate}"
        break
    fi
done

# Install torch from CPU index (NPU builds need CPU torch, not CUDA)
# Install torchvision from cache if available, otherwise from CPU index
# Install torch_npu from cache
if [ -n "${torchvision_wheel}" ]; then
    echo "Installing torchvision from cached wheel..."
    python -m pip install --no-cache-dir --force-reinstall torch==2.13.0+cpu "${torchvision_wheel}" PyYAML "${torch_npu_wheel}" --index-url https://download.pytorch.org/whl/cpu/ --extra-index-url https://pypi.org/simple
else
    echo "Installing from network..."
    python -m pip install --no-cache-dir --force-reinstall torch==2.13.0+cpu "torchvision==${TORCHVISION_VERSION}+cpu" --index-url https://download.pytorch.org/whl/cpu/ && python -m pip install --no-cache-dir PyYAML "${torch_npu_wheel}"
fi

cd "${SOURCE_DIR}"
cann_lib_dir=/usr/local/Ascend/cann-${CANN_VERSION}/${CANN_ARCH_DIR}/lib64
if [ ! -e "${cann_lib_dir}/libhccl.so" ] && [ -e "${cann_lib_dir}/libhcomm.so" ]; then
    ln -s libhcomm.so "${cann_lib_dir}/libhccl.so"
fi

# Patch setup.py to work with torch_npu 2.13.0rc1 which doesn't have torch_npu.utils
if grep -q "from torch_npu.utils.cpp_extension import NpuExtension" setup.py; then
    echo "Patching setup.py for torch_npu 2.13.0rc1 compatibility..."
    sed -i 's/from torch_npu.utils.cpp_extension import NpuExtension/from torch.utils.cpp_extension import CppExtension as NpuExtension/' setup.py
fi

TORCH_DEVICE_BACKEND_AUTOLOAD=0 python setup.py bdist_wheel
cp dist/torchvision_npu*.whl "${OUT_DIR}/"
