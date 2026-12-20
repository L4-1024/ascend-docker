#!/usr/bin/env bash
# software: torchcodec, yunchang, audiotools, diffusers
# 安装共享通用 Python 依赖到 mamba 主环境：先装 staging wheel，再装 all-layer.txt
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"

echo "=== Layer 6: Installing common Python deps ==="

# --- 先安装 staging wheel（torchcodec, yunchang, audiotools, diffusers） ---
shopt -s nullglob
wheels=()
for pattern in "torchcodec-*.whl" "yunchang-*.whl" "descript_audiotools-*.whl" "diffusers-*.whl"; do
    for f in "${STAGE_DIR}"/${pattern}; do
        wheels+=("$f")
    done
done
shopt -u nullglob

if [ ${#wheels[@]} -gt 0 ]; then
    uv pip install "${wheels[@]}" --no-deps
fi

# --- 通用 Python 依赖 ---
uv pip install -r "${REQUIREMENTS_DIR}/all-layer.txt" \
    --exclude "${REQUIREMENTS_DIR}/npu-exclude.txt" \
    --prerelease=allow
# --- 显式安装被 exclude 控制版本的包 ---
# npu-exclude.txt 排除了 transformers/protobuf 以防止 vllm 依赖解析时版本漂移，
# 但主环境仍需要这些包的规范版本（由 layer-core.txt 和 layer-data-tools.txt 定义）。
uv pip install transformers==5.27.1 tokenizers==0.23.3 huggingface-hub==2.8.0 protobuf==7.36.2 numpy==2.4.6
# --- 单独安装 lerobot（不解析依赖，避免版本冲突） ---
uv pip install lerobot==0.3.3 --no-deps
echo "=== Layer 6: Common Python deps installation complete ==="

# --- 单独安装 ptlflow（不解析依赖，避免与 tensorboard==2.21.0 冲突） ---
uv pip install ptlflow==0.4.2 --no-deps

# --- 单独安装 scenedetect（不解析依赖，避免与 huggingface-hub==1.24.0 的 click>=8.4.2 冲突） ---
uv pip install scenedetect==0.6.7.1 --no-deps
