#!/usr/bin/env bash
# software: mindiesd, sglang, sgl-kernel-npu, deep-ep, mindstudio-service-profiler
# 按推理引擎生态分组安装，每个生态的依赖和补丁集中处理
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"
PYTHON_VERSION="${PYTHON_VERSION:?PYTHON_VERSION is required}"
exclude_file="${REQUIREMENTS_DIR}/npu-exclude.txt"

echo "=== Layer 7: Installing inference engines ==="

# --- 环境准备 ---
export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH
export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH
set +u
source /usr/local/Ascend/ascend-toolkit/set_env.sh
set -u

# --- MindIE-SD (Stable Diffusion 推理引擎) ---
mindiesd_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name 'mindiesd-*.whl' | head -n 1 || true)
if [ -n "${mindiesd_wheel}" ]; then
    uv pip install "${mindiesd_wheel}" --no-deps --no-cache-dir
    chmod 640 "/opt/mamba/lib/python${PYTHON_VERSION}/site-packages/mindiesd/plugin/libPTAExtensionOPS.so"
fi

# --- SGLang 生态 (sglang + sgl-kernel-npu + deep-ep) ---
sglang_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name 'sglang-*.whl' | head -n 1)
test -n "${sglang_wheel}"

# 收集 sgl-kernel-npu 和 deep-ep wheels
sglang_kernel_wheels=()
for pattern in deep_ep*.whl sgl_kernel_npu*.whl; do
    for wheel in "${STAGE_DIR}"/${pattern}; do
        if [ -f "$wheel" ]; then
            sglang_kernel_wheels+=("$wheel")
        fi
    done
done

# 安装 SGLang 主包（带 all_npu extras）
uv pip install "${sglang_wheel}[all_npu]" --exclude "${exclude_file}" --no-cache-dir

# 安装 SGLang 内核扩展
if [ ${#sglang_kernel_wheels[@]} -gt 0 ]; then
    uv pip install "${sglang_kernel_wheels[@]}" --exclude "${exclude_file}" --no-cache-dir
fi

# 创建 deep_ep so 软链接
cd "$(python -m pip show deep-ep | grep -E '^Location:' | awk '{print $2}')" && \
    ln -sf deep_ep/deep_ep_cpp*.so . 2>/dev/null || true

# 验证 cache_dit 可用（SGLang 依赖）
python -c 'import importlib.util; assert importlib.util.find_spec("cache_dit") is not None'

# --- MindStudio Service Profiler ---
profiler_wheels=()
for wheel in "${STAGE_DIR}"/mindstudio_service_profiler/*.whl; do
    if [ -f "$wheel" ]; then
        profiler_wheels+=("$wheel")
    fi
done

if [ ${#profiler_wheels[@]} -gt 0 ]; then
    uv pip install "${profiler_wheels[@]}" --exclude "${exclude_file}" --no-cache-dir
fi

# --- pip check 验证 ---
python -m pip check > /tmp/python-npu-pip-check.log 2>&1 || true
cat /tmp/python-npu-pip-check.log
missing_requirements=$(grep 'which is not installed' /tmp/python-npu-pip-check.log | \
    grep -Ev '^(te .* requires tornado|mindstudio-insight-jupyterlab .* requires (jupyterlab|tornado)|descript-audiotools .* requires (argbind|ffmpy|flatten-dict|julius|markdown2|pyloudnorm|pystoi|randomname|torch-stoi)|triton-ascend .* requires (pytest-xdist|triton)|xgrammar .* requires triton|openai-whisper .* requires triton|mindspeed .* requires (gpytorch|pytest-mock)|mindspeed-mm .* requires (beartype|bs4|gpytorch|pandarallel|pytest-mock|qwen-vl-utils|torchdata)), which is not installed\.$' || true)
if [ -n "${missing_requirements}" ]; then
    echo "python-npu has missing Python dependencies:" >&2
    echo "${missing_requirements}" >&2
    exit 1
fi

# 清理
rm -rf "${STAGE_DIR}"

echo "=== Layer 7: Inference engines installation complete ==="
