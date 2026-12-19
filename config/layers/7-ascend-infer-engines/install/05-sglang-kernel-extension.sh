#!/usr/bin/env bash
# software: sglang, sglang-omni, sgl-kernel-npu, deep-ep
# 安装 SGLang 推理引擎生态：主包 + 内核扩展 + deep_ep 软链接
set -euo pipefail

export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"
exclude_file="${REQUIREMENTS_DIR}/npu-exclude.txt"

echo "=== Layer 7: Installing SGLang ecosystem ==="

# --- 环境准备 ---
export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH
export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH
set +u
source /usr/local/Ascend/ascend-toolkit/set_env.sh
set -u

# --- SGLang 主包 (带 all_npu extras) ---
sglang_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name 'sglang-*.whl' | head -n 1)
test -n "${sglang_wheel}"

uv pip install "${sglang_wheel}[all_npu]" --exclude "${exclude_file}"

# sglang[all_npu] 会将 openai 降级至 2.6.1、transformers 降级至 5.19.0；恢复 Layer 6 锁定版本
uv pip install --no-deps --force-reinstall "openai==3.74.1" "transformers==5.27.1" "tokenizers==0.23.3" "huggingface-hub==2.8.0"

# --- SGLang Omni (纯 Python 包，--no-deps 避免引入 CUDA 13 依赖与版本覆盖) ---
sglang_omni_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name 'sglang_omni-*.whl' | head -n 1 || true)
if [ -n "${sglang_omni_wheel}" ]; then
    uv pip install "${sglang_omni_wheel}" --no-deps
fi

# --- sgl-kernel-npu + deep-ep ---
sglang_kernel_wheels=()
for pattern in deep_ep*.whl sgl_kernel_npu*.whl; do
    for wheel in "${STAGE_DIR}"/${pattern}; do
        if [ -f "$wheel" ]; then
            sglang_kernel_wheels+=("$wheel")
        fi
    done
done

if [ ${#sglang_kernel_wheels[@]} -gt 0 ]; then
    uv pip install "${sglang_kernel_wheels[@]}" --exclude "${exclude_file}"
fi

# 创建 deep_ep so 软链接
cd "$(python -m pip show deep-ep | grep -E '^Location:' | awk '{print $2}')" && \
    ln -sf deep_ep/deep_ep_cpp*.so . 2>/dev/null || true

# 验证 cache_dit 可用（SGLang 依赖）
python -c 'import importlib.util; assert importlib.util.find_spec("cache_dit") is not None'

echo "=== Layer 7: SGLang ecosystem installation complete ==="
