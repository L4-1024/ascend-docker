#!/usr/bin/env bash
# software: (无，software.json 为空)
# 克隆并安装 workspace 仓库（验证框架、推理仓库、模型工具等）
set -euo pipefail

# Activate conda base environment for uv pip
source /opt/mamba/etc/profile.d/conda.sh && conda activate base

WORKSPACE="${WORKSPACE:-/workspace}"
WORKSPACE_STAGE="/tmp/workspace-stage"

echo "=== Layer 8: Cloning workspace repos ==="

# --- 准备临时目录 ---
rm -rf "${WORKSPACE_STAGE}"
mkdir -p "${WORKSPACE_STAGE}/ascend-sact" "${WORKSPACE_STAGE}/thirdparty"

# --- 克隆 Ascend-SACT 仓库 ---
echo ">>> Cloning Ascend-SACT repos..."
cd "${WORKSPACE_STAGE}/ascend-sact"
git clone --depth 1 https://gitcode.com/Ascend-SACT/ascend-test.git
git clone --depth 1 https://gitcode.com/Ascend-SACT/efficient-ai-infrastructure.git
git clone --depth 1 https://gitcode.com/Ascend-SACT/ascend-registry.git
git clone --depth 1 https://gitcode.com/Ascend-SACT/ascend-inference.git
git clone --depth 1 https://gitcode.com/Ascend-SACT/npu-adapter.git

# --- 克隆第三方仓库 ---
echo ">>> Cloning third-party repos..."
cd "${WORKSPACE_STAGE}/thirdparty"

# Wan2.2
git clone --depth 1 https://modelers.cn/MindIE/Wan2.2.git
sed -i 's/fused=True/fused=False/g' "${WORKSPACE_STAGE}/thirdparty/Wan2.2/wan/distributed/sequence_parallel.py"
sed -i 's/fused=True/fused=False/g' "${WORKSPACE_STAGE}/thirdparty/Wan2.2/wan/modules/model.py"

# Qwen-Image
git clone --depth 1 https://modelers.cn/MindIE/Qwen-Image.git

# MOVA
git clone --depth 1 https://gitcode.com/leland17/MOVA.git -b feat/npu

# Run_Benchmark
git clone --depth 1 -b main https://gitcode.com/Ascend-SACT/Run_Benchmark.git

# msmodelslim
git clone --depth 1 https://gitcode.com/Ascend/msmodelslim.git
cd msmodelslim
rm -rf build/ dist/ *.egg-info/
uv pip uninstall msmodelslim 2>/dev/null || true
umask 027
uv pip install . --no-cache-dir

# --- 移动到最终位置 ---
echo ">>> Moving repos to final location..."
rm -rf "${WORKSPACE}"
mkdir -p "${WORKSPACE}"
cp -a "${WORKSPACE_STAGE}/." "${WORKSPACE}/"
rm -rf "${WORKSPACE_STAGE}"

# --- 安装 Python 包 ---
echo ">>> Installing Python packages..."
cd "${WORKSPACE}"
uv pip install -e "${WORKSPACE}/ascend-sact/ascend-test"
uv pip install -e "${WORKSPACE}/ascend-sact/efficient-ai-infrastructure"
uv pip install -e "${WORKSPACE}/ascend-sact/npu-adapter" --no-deps

# --- 清理 .git 目录 ---
echo ">>> Cleaning up .git directories..."
find "${WORKSPACE}" -type d -name ".git" -exec rm -rf {} +

echo "=== Layer 8: Workspace repos installation complete ==="
