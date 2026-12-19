#!/usr/bin/env bash
# software: (无，software.json 为空)
# 克隆并安装 workspace 仓库（验证框架、推理仓库、模型工具等）
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

# 本层（workspace editable 安装 + latest 补丁）解析依赖时只走国内 PyPI 镜像，
# 排除基础镜像 uv.toml 里的 download.pytorch.org/whl/cpu 索引：
# torch/torch-npu 已由底层安装，本层不会重新拉取 torch；但 uv 的
# unsafe-best-match 策略会对每个包查询所有索引，查询 pytorch.org 取 bracex 等
# 纯 PyPI 包时会因 403/超时（arm64 节点到 download.pytorch.org 网络差）被当作
# 致命错误，导致整个解析失败而不回退 PyPI。
export UV_CONFIG_FILE="$(mktemp)"
cat > "${UV_CONFIG_FILE}" <<'EOF'
index-strategy = "unsafe-best-match"
[[index]]
url = "https://mirrors.huaweicloud.com/repository/pypi/simple"
default = true
[[index]]
url = "https://mirrors.aliyun.com/pypi/simple/"
[[index]]
url = "https://pypi.tuna.tsinghua.edu.cn/simple"
EOF

WORKSPACE="${WORKSPACE:-/workspace}"

echo "=== Layer 9: Cloning workspace repos ==="

# 只清理本层要写入的两个子目录，直接克隆到最终位置。
# 不能 rm -rf ${WORKSPACE}：会抹掉第 6/7 层在 /workspace 下建的
# vllm/vllm_omni/sglang/vllm_ascend 等推理引擎软链接。
# 无需临时目录中转：Docker RUN 失败即丢弃整层，不存在半成品残留问题，
# 直接克隆还省掉一次 cp -a 的 double I/O。
rm -rf "${WORKSPACE}/ascend-sact" "${WORKSPACE}/thirdparty"
mkdir -p "${WORKSPACE}/ascend-sact" "${WORKSPACE}/thirdparty"

# --- 克隆 Ascend-SACT 仓库 ---
echo ">>> Cloning Ascend-SACT repos..."
cd "${WORKSPACE}/ascend-sact"
git clone --depth 1 https://gitcode.com/Ascend-SACT/ascend-test.git
git clone --depth 1 https://gitcode.com/Ascend-SACT/efficient-ai-infrastructure.git
git clone --depth 1 https://gitcode.com/Ascend-SACT/ascend-registry.git
git clone --depth 1 https://gitcode.com/Ascend-SACT/ascend-inference.git
git clone --depth 1 https://gitcode.com/Ascend-SACT/npu-adapter.git

# --- 克隆第三方仓库 ---
echo ">>> Cloning third-party repos..."
cd "${WORKSPACE}/thirdparty"

# Wan2.2
git clone --depth 1 https://modelers.cn/MindIE/Wan2.2.git
sed -i 's/fused=True/fused=False/g' "${WORKSPACE}/thirdparty/Wan2.2/wan/distributed/sequence_parallel.py"
sed -i 's/fused=True/fused=False/g' "${WORKSPACE}/thirdparty/Wan2.2/wan/modules/model.py"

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
uv pip install .

# --- 安装 Python 包（editable，需在最终路径） ---
echo ">>> Installing Python packages..."
uv pip install -e "${WORKSPACE}/ascend-sact/ascend-test" --no-deps --no-build-isolation || echo "WARN: ascend-test installation failed, skipping"
uv pip install -e "${WORKSPACE}/ascend-sact/efficient-ai-infrastructure"
uv pip install -e "${WORKSPACE}/ascend-sact/npu-adapter" --no-deps


echo "=== Layer 9: Workspace repos installation complete ==="
