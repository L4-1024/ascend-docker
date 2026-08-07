#!/usr/bin/env bash
set -euxo pipefail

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
python -m pip install --no-cache-dir "setuptools-scm>=8.0" nanobind pybind11 "cmake>=3.26"

# Patch requirements.txt to align with the cp313 base image stack.
# Uses a Python helper that warns when a target line is not found (upstream may have changed).
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python "${SCRIPT_DIR}/patch_requirements.py" requirements.txt \
    skip torch \
    skip torchvision \
    skip torchaudio \
    skip torch-npu \
    skip triton-ascend \
    replace memfabric_hybrid "memfabric-zbal==1.1.4" \
    skip memcache_hybrid \
    skip transformers

python -m build --wheel --no-isolation --skip-dependency-check --outdir "${OUT_DIR}"
