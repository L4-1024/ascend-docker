#!/usr/bin/env bash
set -euxo pipefail
export MAX_JOBS=3
export CMAKE_BUILD_PARALLEL_LEVEL=3

source /usr/local/Ascend/ascend-toolkit/set_env.sh
python -m pip install --no-cache-dir pybind11 "cmake>=3.26" ninja

# Prevent torch_npu bundled graph headers from shadowing CANN 9.2.5 graph headers
TORCH_NPU_GRAPH_INC="/opt/mamba/lib/python${PYTHON_VERSION:-3.13}/site-packages/torch_npu/include/graph"
CANN_GRAPH_INC="/usr/local/Ascend/cann-${CANN_VERSION:-9.2.5}/${CANN_ARCH_DIR}/include/graph"
if [ -d "${TORCH_NPU_GRAPH_INC}" ] && [ -d "${CANN_GRAPH_INC}" ]; then
    for f in "${TORCH_NPU_GRAPH_INC}"/*.h; do
        [ -e "$f" ] || continue
        base="$(basename "$f")"
        if [ -f "${CANN_GRAPH_INC}/${base}" ]; then
            rm -f "$f"
        fi
    done
fi

cd "${SOURCE_DIR}"
sed -i "s#add_compile_options(-hno-unused-parameter -lno-unused-function -Wunused-value -Wcast-align)#add_compile_options( -lno-unused-function -Wunused-value -Wcast-align)#g" CMakeLists.txt

# CANN 9.2.5 toolkit-only base has no opp/built-in/ops_transformer; preserve repo-bundled moe_distribute_base.h
if [ -f csrc/deepep/ops2/op_kernel/CMakeLists.txt ]; then
    python3 - << "PY"
from pathlib import Path
p = Path("csrc/deepep/ops2/op_kernel/CMakeLists.txt")
txt = p.read_text()
txt = txt.replace(
    "execute_process(\n        COMMAND ${CMAKE_COMMAND} -E copy \"${MOE_BASE_H_SRC}\" \"${MOE_BASE_H_DST}\"\n        RESULT_VARIABLE copy_base_result\n)",
    "if(EXISTS \"${MOE_BASE_H_SRC}\")\nexecute_process(\n        COMMAND ${CMAKE_COMMAND} -E copy \"${MOE_BASE_H_SRC}\" \"${MOE_BASE_H_DST}\"\n        RESULT_VARIABLE copy_base_result\n)\nelse()\nset(copy_base_result 0)\nendif()"
)
txt = txt.replace(
    "execute_process(\n        COMMAND ${CMAKE_COMMAND} -E copy \"${MOE_COMM_CTX_H_SRC}\" \"${MOE_COMM_CTX_H_DST}\"\n        RESULT_VARIABLE copy_comm_result\n)",
    "if(EXISTS \"${MOE_COMM_CTX_H_SRC}\")\nexecute_process(\n        COMMAND ${CMAKE_COMMAND} -E copy \"${MOE_COMM_CTX_H_SRC}\" \"${MOE_COMM_CTX_H_DST}\"\n        RESULT_VARIABLE copy_comm_result\n)\nelse()\nset(copy_comm_result 0)\nendif()"
)
p.write_text(txt)
PY
fi

# CANN 9.2.5 pto/common/type.hpp already defines SYNC_AIV_FLAG/SYNC_AIC_FLAG/SYNC_AIC_AIV_FLAG/SYNC_AIV_ONLY_ALL
if [ -f csrc/mega_chunk_gdn/op_kernel/mega_kernel.cpp ]; then
    sed -i -E "/^constexpr uint16_t SYNC_(AIV_FLAG|AIC_FLAG|AIC_AIV_FLAG|AIV_ONLY_ALL) = /d" csrc/mega_chunk_gdn/op_kernel/mega_kernel.cpp
fi

bash build.sh -a deepep2
bash build.sh -a kernels
cp output/deep_ep*.whl "${OUT_DIR}/"
cp output/sgl_kernel_npu*.whl "${OUT_DIR}/"
