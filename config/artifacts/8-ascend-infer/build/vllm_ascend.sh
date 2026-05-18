#!/usr/bin/env bash
set -euxo pipefail

case "${DEVICE}" in
    a2) export SOC_VERSION=ascend910b1 ;;
    a3) export SOC_VERSION=ascend910_9391 ;;
    a5) export SOC_VERSION=ascend950 ;;
    *)
        echo "Unsupported DEVICE=${DEVICE}" >&2
        exit 1
        ;;
esac

source /usr/local/Ascend/ascend-toolkit/set_env.sh
source /usr/local/Ascend/nnal/atb/set_env.sh
export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}:/usr/local/Ascend/ascend-toolkit/latest/$(uname -i)-linux/devlib"

cd "${SOURCE_DIR}"
sed -i 's/^torch==2\.9\.0$/# skipped for cp313 base image: torch==2.9.0/' requirements.txt
sed -i 's/^torchvision==0\.24\.0$/# skipped for cp313 base image: torchvision==0.24.0/' requirements.txt
sed -i 's/^torchaudio==2\.9\.0$/# skipped for cp313 base image: torchaudio==2.9.0/' requirements.txt
sed -i 's/^torch-npu==2\.9\.0$/# skipped for cp313 base image: torch-npu==2.9.0/' requirements.txt
sed -i 's/^triton-ascend==3\.2\.0$/# provided by local cp313 wheel: triton-ascend==3.2.1/' requirements.txt
sed -i 's/^memfabric_hybrid$/memfabric-zbal==1.1.0/' requirements.txt
sed -i 's/^memcache_hybrid$/# skipped for cp313 base image: memcache_hybrid/' requirements.txt
sed -i 's/if(NOT ${TORCH_VERSION} VERSION_EQUAL "2.9.0")/if(NOT ("${TORCH_VERSION}" MATCHES "^2\\.(9|10)\\.0"))/' CMakeLists.txt
sed -i 's/Expected PyTorch version 2.9.0, but found ${TORCH_VERSION}/Expected PyTorch version 2.9.0 or 2.10.0*, but found ${TORCH_VERSION}/' CMakeLists.txt
python -m build --wheel --no-isolation --outdir "${OUT_DIR}"
