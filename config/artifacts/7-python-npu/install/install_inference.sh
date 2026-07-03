#!/usr/bin/env bash
# software: sglang, vllm, vllm_ascend, memfabric_zbal, mooncake (transfer engine),
#           sgl_kernel_npu, mindstudio_service_profiler, vllm_omni
# 安装推理引擎 + 兼容性补丁 + pip check 验证
set -euo pipefail

# Activate conda base environment for uv pip
source /opt/mamba/etc/profile.d/conda.sh && conda activate base

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-/tmp/requirements}"

echo "=== Layer 7: Installing inference engines ==="

# --- 推理引擎安装 ---
exclude_file="${REQUIREMENTS_DIR}/exclude.txt"
sglang_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name 'sglang-*.whl' | head -n 1)
vllm_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name 'vllm-*.whl' | grep -v 'vllm_ascend\|vllm_omni' | head -n 1)

test -n "${sglang_wheel}"
test -n "${vllm_wheel}"

uv pip install "${vllm_wheel}[audio]" --exclude "${exclude_file}" --no-cache-dir
uv pip install "${STAGE_DIR}"/memfabric_zbal-*.whl --exclude "${exclude_file}" --no-cache-dir
uv pip install "${STAGE_DIR}"/vllm_ascend-*.whl --exclude "${exclude_file}" --no-cache-dir
uv pip install "${STAGE_DIR}"/mooncake_transfer_engine-*.whl --exclude "${exclude_file}" --no-cache-dir
uv pip install "${sglang_wheel}[all_npu]" --exclude "${exclude_file}" --no-cache-dir
uv pip install "${STAGE_DIR}"/vllm_omni-*.whl --exclude "${exclude_file}" --no-cache-dir

# 验证 cache_dit 可用
python -c 'import importlib.util; assert importlib.util.find_spec("cache_dit") is not None'

# MindStudio Service Profiler
if compgen -G "${STAGE_DIR}/mindstudio_service_profiler/*.whl" > /dev/null; then
    uv pip install "${STAGE_DIR}"/mindstudio_service_profiler/*.whl \
        --exclude "${exclude_file}" --no-cache-dir
fi

# sgl-kernel-npu
uv pip install "${STAGE_DIR}"/deep_ep*.whl "${STAGE_DIR}"/sgl_kernel_npu*.whl \
    --exclude "${exclude_file}" --no-cache-dir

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
