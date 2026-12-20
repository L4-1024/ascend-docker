#!/usr/bin/env bash
set -euxo pipefail
export MAX_JOBS=5
export CMAKE_BUILD_PARALLEL_LEVEL=5

case "${DEVICE}" in
    a2) export SOC_VERSION=ascend910b1 ;;
    a3) export SOC_VERSION=ascend910_9391 ;;
    a5) export SOC_VERSION=ascend950dt_950x ;;
    *)
        echo "Unsupported DEVICE=${DEVICE}" >&2
        exit 1
        ;;
esac

set +u
source /usr/local/Ascend/ascend-toolkit/set_env.sh
source /usr/local/Ascend/nnal/atb/set_env.sh
set -u
export LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}:/usr/local/Ascend/ascend-toolkit/latest/$(uname -i)-linux/devlib"

cd "${SOURCE_DIR}"
python -m pip install --no-cache-dir "setuptools-scm>=8.0" build wheel nanobind pybind11 "cmake>=3.26" ninja regex decorator attrs scipy psutil sympy cloudpickle ml-dtypes tornado protobuf

# Remove torch_npu/include/graph headers that overlap with CANN 9.2.5 include/graph
TORCH_NPU_GRAPH="$(python -c "import torch_npu, pathlib; print(pathlib.Path(torch_npu.__file__).parent / \"include\" / \"graph\")")"
CANN_GRAPH="/usr/local/Ascend/ascend-toolkit/latest/include/graph"
if [ -d "${TORCH_NPU_GRAPH}" ] && [ -d "${CANN_GRAPH}" ]; then
    for h in "${TORCH_NPU_GRAPH}"/*.h; do
        [ -e "$h" ] || continue
        base="$(basename "$h")"
        if [ -e "${CANN_GRAPH}/${base}" ]; then
            rm -f "$h"
        fi
    done
fi

# Patch requirements.txt to align with the cp313 base image stack.
# Uses a Python helper that warns when a target line is not found (upstream may have changed).
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python "${SCRIPT_DIR}/patch_requirements.py" requirements.txt \
    skip torch \
    skip torchvision \
    skip torchaudio \
    skip torch-npu \
    skip triton-ascend \
    replace memfabric-hybrid "memfabric-zbal==1.3.1" \
    skip memcache-hybrid \
    skip transformers

# Skip A5 gmm_swiglu_oai_mx_quant when CANN toolkit lacks private blaze/gemm headers
if [ "${DEVICE}" = "a5" ] && [ -f csrc/build_aclnn.sh ]; then
    sed -i -E '/^[[:space:]]*"gmm_swiglu_oai_mx_quant"[[:space:]]*$/d' csrc/build_aclnn.sh
fi

# Allow custom ops .run installer to skip runtime shared-library validation (libopapi_math.so comes from L8 device ops)
if [ -f csrc/build_aclnn.sh ]; then
    sed -i -E "s|(--install-path=)|--force \1|g" csrc/build_aclnn.sh
fi

# Relax strict PyTorch 2.10.0 version check in CMakeLists.txt (base image uses PyTorch 2.13.0 + Python 3.13)
if [ -f CMakeLists.txt ]; then
    sed -i -E 's/message\(FATAL_ERROR "Expected PyTorch version/message(WARNING "Expected PyTorch version/' CMakeLists.txt
    sed -i -E 's/set\(PYTHON_SUPPORTED_VERSIONS "3\.9" "3\.10" "3\.11" "3\.12"\)/set(PYTHON_SUPPORTED_VERSIONS "3.9" "3.10" "3.11" "3.12" "3.13")/' CMakeLists.txt
fi

# Persist vllm_ascend custom-op build_cache inside BuildKit cache mount for fast retries
mkdir -p "/root/.cache/uv/vllm_ascend_csrc_cache_${DEVICE}"
rm -rf csrc/build_cache
ln -sfn "/root/.cache/uv/vllm_ascend_csrc_cache_${DEVICE}" csrc/build_cache

python -m build --wheel --no-isolation --skip-dependency-check --outdir "${OUT_DIR}"
