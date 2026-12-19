#!/usr/bin/env bash
set -euxo pipefail
export MAX_JOBS="${MAX_JOBS:-3}"
export CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-3}"

# Source CANN environment explicitly for operator compilation
source /usr/local/Ascend/ascend-toolkit/set_env.sh || true

# Set ASCEND_CANN_PACKAGE_PATH if not already set (required by build_ascendc_ops.sh)
if [ -z "${ASCEND_CANN_PACKAGE_PATH:-}" ]; then
    export ASCEND_CANN_PACKAGE_PATH="${ASCEND_TOOLKIT_HOME:-/usr/local/Ascend/ascend-toolkit/latest}"
fi

# Ensure CANN toolkit Python packages are in PYTHONPATH for msopgen
if [ -d "${ASCEND_CANN_PACKAGE_PATH}/python/site-packages" ]; then
    export PYTHONPATH="${ASCEND_CANN_PACKAGE_PATH}/python/site-packages:${PYTHONPATH:-}"
fi

# Prevent torch_npu from crashing during import (no NPU hardware in build container)
export TORCH_DEVICE_BACKEND_AUTOLOAD=0

# Install Python dependencies required by CANN TBE/msopgen for operator code generation
pip install decorator scipy numpy attrs sympy requests pylint pycparser psutil pyyaml

cd "${SOURCE_DIR}"
cann_lib_dir=/usr/local/Ascend/cann-${CANN_VERSION}/${CANN_ARCH_DIR}/lib64
if [ ! -e "${cann_lib_dir}/libopapi.so" ] && [ -e "${cann_lib_dir}/libopapi_oam.so" ]; then
    ln -s libopapi_oam.so "${cann_lib_dir}/libopapi.so"
fi

# Exclude ops requiring internal aclnn_kernels/* headers absent in CANN 9.2.5 toolkit-only base
if [ ! -d "${ASCEND_CANN_PACKAGE_PATH}/include/aclnn_kernels" ]; then
    export ASCEND_OP_NAME="laser_attention;la_preprocess;ada_block_sparse_attention;sparse_block_estimate;norm_rope_concat;quant_flash_attn;fused_infer_attention_score;mul_add;quant_four_over_six_a5"
fi

# Patch build_ops.sh to skip TIK ops (msopgen templates not available in build env)
if [ -f "build/build_ops.sh" ]; then
    sed -i '/build_tik_ops\.sh/s/^/# SKIPPED: /' build/build_ops.sh || true
fi

# Patch build_plugin.sh: upstream uses unbounded `cmake --build plugin_build -j`, which OOMs 14GiB hosts
if [ -f "build/build_plugin.sh" ]; then
    sed -i "s|cmake --build plugin_build -j\$|cmake --build plugin_build -j${MAX_JOBS}|" build/build_plugin.sh
fi

pip install build wheel
python -m build --wheel --no-isolation

cp dist/mindiesd-*.whl "${OUT_DIR}/"
