#!/usr/bin/env bash
# software: mindiesd, mindstudio-service-profiler
# 按推理引擎生态分组安装，每个生态的依赖和补丁集中处理
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"
PYTHON_VERSION=$(/opt/mamba/bin/python -c "import sys; print(f\"{sys.version_info.major}.{sys.version_info.minor}\")")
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
    uv pip install "${mindiesd_wheel}" --no-deps
    chmod 640 "/opt/mamba/lib/python${PYTHON_VERSION}/site-packages/mindiesd/plugin/libPTAExtensionOPS.so"
fi

# --- MindStudio Service Profiler ---
profiler_wheels=()
for wheel in "${STAGE_DIR}"/ms_service_profiler-*.whl "${STAGE_DIR}"/ms_serviceparam_optimizer-*.whl "${STAGE_DIR}"/evalscopeplugin-*.whl; do
    if [ -f "$wheel" ] && [[ "$wheel" != *"*"* ]]; then
        profiler_wheels+=("$wheel")
    fi
done

if [ ${#profiler_wheels[@]} -gt 0 ]; then
    uv pip install "${profiler_wheels[@]}" --exclude "${exclude_file}"
fi

# --- pip check 验证 ---
python -m pip check > /tmp/python-npu-pip-check.log 2>&1 || true
cat /tmp/python-npu-pip-check.log
missing_requirements=$(grep 'which is not installed' /tmp/python-npu-pip-check.log | \
    grep -Ev '^(te .* requires tornado|mindstudio-insight-jupyterlab .* requires (jupyterlab|tornado)|descript-audiotools .* requires (argbind|ffmpy|flatten-dict|importlib-resources|julius|markdown2|pyloudnorm|pystoi|randomname|torch-stoi)|triton-ascend .* requires (pytest-xdist|triton)|xgrammar .* requires triton|openai-whisper .* requires triton|mindspeed .* requires (gpytorch|pytest-mock)|mindspeed-mm .* requires (beartype|bs4|gpytorch|jsonargparse|pandarallel|pytest-mock|qwen-vl-utils|torchdata)|ptlflow .* requires (kaleido|lightning|pypng)|lerobot .* requires (deepdiff|draccus|gymnasium|pynput|pyserial|rerun-sdk)|affinity-sched .* requires argparse|sglang-omni .* requires (decord|torch-memory-saver|dots-tts|flashinfer-python|gradio|jiwer|logger|mooncake-transfer-engine-cuda13|nemo-text-processing|nixl-cu13|onnxruntime-gpu|pytest-asyncio|pytest-xdist|qwen-vl-utils|s3prl|silero-vad|zhon)|pyiqa .* requires bitsandbytes), which is not installed\.$' || true)
if [ -n "${missing_requirements}" ]; then
    echo "python-npu has missing Python dependencies:" >&2
    echo "${missing_requirements}" >&2
    exit 1
fi

# 清理
rm -rf "${STAGE_DIR}" 2>/dev/null || true

echo "=== Layer 7: Inference engines installation complete ==="
