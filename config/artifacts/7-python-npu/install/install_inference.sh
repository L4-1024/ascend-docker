#!/usr/bin/env bash
# software: mindiesd, sglang, vllm_ascend, memfabric_zbal, mooncake (transfer engine),
#           sgl_kernel_npu, mindstudio_service_profiler
# 安装推理引擎 + 兼容性补丁 + pip check 验证
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-/tmp/requirements}"
PYTHON_VERSION="${PYTHON_VERSION:?PYTHON_VERSION is required}"

echo "=== Layer 7: Installing inference engines ==="

# --- MindIE-SD (Stable Diffusion 推理引擎) ---
export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH
export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH
set +u
source /usr/local/Ascend/ascend-toolkit/set_env.sh
set -u

mindiesd_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name 'mindiesd-*.whl' | head -n 1 || true)
if [ -n "${mindiesd_wheel}" ]; then
    uv pip install "${mindiesd_wheel}" --no-deps --no-cache-dir
    chmod 640 "/opt/mamba/lib/python${PYTHON_VERSION}/site-packages/mindiesd/plugin/libPTAExtensionOPS.so"
fi

# --- 其他推理引擎 ---
exclude_file="${REQUIREMENTS_DIR}/exclude.txt"
sglang_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name 'sglang-*.whl' | head -n 1)

test -n "${sglang_wheel}"

# 收集 wheel 文件到数组，避免 glob 模式未展开的问题
inference_wheels=()
for pattern in memfabric_zbal-*.whl vllm_ascend-*.whl mooncake_transfer_engine-*.whl; do
    for wheel in "${STAGE_DIR}"/${pattern}; do
        if [ -f "$wheel" ]; then
            inference_wheels+=("$wheel")
        fi
    done
done

if [ ${#inference_wheels[@]} -gt 0 ]; then
    uv pip install "${inference_wheels[@]}" --exclude "${exclude_file}" --no-cache-dir
fi

uv pip install "${sglang_wheel}[all_npu]" --exclude "${exclude_file}" --no-cache-dir

# 验证 cache_dit 可用
python -c 'import importlib.util; assert importlib.util.find_spec("cache_dit") is not None'

# MindStudio Service Profiler
profiler_wheels=()
for wheel in "${STAGE_DIR}"/mindstudio_service_profiler/*.whl; do
    if [ -f "$wheel" ]; then
        profiler_wheels+=("$wheel")
    fi
done

if [ ${#profiler_wheels[@]} -gt 0 ]; then
    uv pip install "${profiler_wheels[@]}" --exclude "${exclude_file}" --no-cache-dir
fi

# sgl-kernel-npu
kernel_wheels=()
for pattern in deep_ep*.whl sgl_kernel_npu*.whl; do
    for wheel in "${STAGE_DIR}"/${pattern}; do
        if [ -f "$wheel" ]; then
            kernel_wheels+=("$wheel")
        fi
    done
done

if [ ${#kernel_wheels[@]} -gt 0 ]; then
    uv pip install "${kernel_wheels[@]}" --exclude "${exclude_file}" --no-cache-dir
fi

# 创建 deep_ep so 软链接
cd "$(python -m pip show deep-ep | grep -E '^Location:' | awk '{print $2}')" && \
    ln -sf deep_ep/deep_ep_cpp*.so . 2>/dev/null || true

# --- vllm-ascend pow 兼容性补丁 ---
site_packages="$(python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
pow_files="$(grep -RIl 'triton\.language\.extra\.ascend\.libdevice\.pow' "${site_packages}/vllm_ascend" || true)"
if [ -n "${pow_files}" ]; then
    printf '%s\n' "${pow_files}" | xargs sed -i 's/triton\.language\.extra\.ascend\.libdevice\.pow/triton.language.extra.libdevice.pow/g'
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
