#!/usr/bin/env bash
# Layer 7: Python-NPU 安装脚本
# 从 /tmp/staging/ 安装 NPU 强依赖包 + 推理引擎
set -euo pipefail

STAGING_DIR="${STAGING_DIR:-/tmp/staging}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-/tmp/requirements}"
PYTHON_VERSION="${PYTHON_VERSION:?PYTHON_VERSION is required}"

echo "=== Layer 7: Installing NPU packages and inference engines ==="

# --- MindSpeed / MindIE ---
export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH
export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH
source /usr/local/Ascend/ascend-toolkit/set_env.sh

mindspeed_mm_wheel=$(find "${STAGING_DIR}" -maxdepth 1 -name 'mindspeed_mm-*.whl' | head -n 1)
uv pip install "${STAGING_DIR}"/mindspeed-*.whl "${mindspeed_mm_wheel}" "${STAGING_DIR}"/mindiesd-*.whl \
    --no-deps --no-cache-dir
uv pip install portalocker==2.8.2 rich==13.7.1 xlsxwriter==3.2.0 openpyxl==3.1.5 --no-cache-dir
uv cache clean
rm -f "${STAGING_DIR}"/mindspeed-*.whl "${STAGING_DIR}"/mindspeed_mm-*.whl "${STAGING_DIR}"/mindiesd-*.whl

chmod 640 "/opt/mamba/envs/ascend-torch/lib/python${PYTHON_VERSION}/site-packages/mindiesd/plugin/libPTAExtensionOPS.so"

# --- NPU 工具包 ---
for whl in mindstudio_insight_jupyterlab-*.whl onnxruntime_cann-*.whl triton_ascend-*.whl; do
    if compgen -G "${STAGING_DIR}/${whl}" > /dev/null; then
        uv pip install "${STAGING_DIR}/${whl}" \
            --exclude "${REQUIREMENTS_DIR}/exclude.txt" --no-cache-dir
    fi
done
uv cache clean

# --- 推理引擎基础依赖 ---
uv pip install -r "${REQUIREMENTS_DIR}/infer.txt" \
    --exclude "${REQUIREMENTS_DIR}/exclude.txt"
uv cache clean

# --- Mooncake native libraries ---
mooncake_tarball=$(find "${STAGING_DIR}" -maxdepth 1 -name 'mooncake-native-*.tar.gz' | head -n 1)
if [ -n "${mooncake_tarball}" ] && [ -s "${mooncake_tarball}" ]; then
    file_count=$(tar -tzf "${mooncake_tarball}" 2>/dev/null | grep -cv '^\./\?$' || true)
    if [ "${file_count}" -gt 0 ]; then
        echo "Installing mooncake native libraries (${file_count} files)"
        tar -xzf "${mooncake_tarball}" -C /usr/local
        ldconfig
    fi
fi

# --- 推理引擎安装 ---
exclude_file="${REQUIREMENTS_DIR}/exclude.txt"
sglang_wheel=$(find "${STAGING_DIR}" -maxdepth 1 -name 'sglang-*.whl' | head -n 1)
vllm_wheel=$(find "${STAGING_DIR}" -maxdepth 1 -name 'vllm-*.whl' | grep -v 'vllm_ascend\|vllm_omni' | head -n 1)

test -n "${sglang_wheel}"
test -n "${vllm_wheel}"

uv pip install "${vllm_wheel}[audio]" --exclude "${exclude_file}" --no-cache-dir
uv pip install "${STAGING_DIR}"/memfabric_zbal-*.whl --exclude "${exclude_file}" --no-cache-dir
uv pip install "${STAGING_DIR}"/vllm_ascend-*.whl --exclude "${exclude_file}" --no-cache-dir
uv pip install "${STAGING_DIR}"/mooncake_transfer_engine-*.whl --exclude "${exclude_file}" --no-cache-dir
uv pip install "${sglang_wheel}[all_npu]" --exclude "${exclude_file}" --no-cache-dir
uv pip install "${STAGING_DIR}"/vllm_omni-*.whl --exclude "${exclude_file}" --no-cache-dir

# 验证 cache_dit 可用
python -c 'import importlib.util; assert importlib.util.find_spec("cache_dit") is not None'

# MindStudio Service Profiler
if compgen -G "${STAGING_DIR}/mindstudio_service_profiler/*.whl" > /dev/null; then
    uv pip install "${STAGING_DIR}"/mindstudio_service_profiler/*.whl \
        --exclude "${exclude_file}" --no-cache-dir
fi

# sgl-kernel-npu
uv pip install "${STAGING_DIR}"/deep_ep*.whl "${STAGING_DIR}"/sgl_kernel_npu*.whl \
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
rm -rf "${STAGING_DIR}"

echo "=== Layer 7: NPU packages and inference engines installation complete ==="
