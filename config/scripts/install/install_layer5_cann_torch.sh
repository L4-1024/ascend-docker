#!/usr/bin/env bash
# Layer 5: CANN-Torch 安装脚本
# 从 /tmp/staging/ 安装 CANN toolkit/NNAL + torch_npu + torchvision_npu
set -euo pipefail

STAGING_DIR="${STAGING_DIR:-/tmp/staging}"
CANN_VERSION="${CANN_VERSION:?CANN_VERSION is required}"
TARGETARCH="${TARGETARCH:?TARGETARCH is required}"

echo "=== Layer 5: Installing CANN ${CANN_VERSION} and NPU PyTorch ==="

# --- CANN toolkit + NNAL 安装 ---
CANN_RUNS=("${STAGING_DIR}"/Ascend-cann-*.run)
if [ ${#CANN_RUNS[@]} -eq 0 ]; then
    echo "ERROR: No CANN .run files found in ${STAGING_DIR}" >&2
    exit 1
fi

install_run() {
    local run_path="$1"; shift
    test -f "$run_path"
    bash "$run_path" --install --force --nox11 --quiet --install-for-all "$@"
}

# 安装 toolkit
install_run "${STAGING_DIR}/Ascend-cann-toolkit_${CANN_VERSION}_linux-${TARGETARCH}.run"

# 设置环境变量以便 NNAL 安装检测 ATB
export ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest
export ASCEND_NNAE_HOME=/usr/local/Ascend/ascend-toolkit/latest
source /usr/local/Ascend/ascend-toolkit/set_env.sh

# 安装 NNAL
install_run "${STAGING_DIR}/Ascend-cann-nnal_${CANN_VERSION}_linux-${TARGETARCH}.run"

# --- torch_npu + torchvision_npu 安装 ---
uv pip install "${STAGING_DIR}"/torch_npu-*.whl --no-deps --no-cache-dir
uv pip install "${STAGING_DIR}"/torchvision_npu-*.whl --no-cache-dir
uv cache clean

# --- CANN 分层优化：将 opp/tools 移到临时目录 ---
cann_root="/usr/local/Ascend/cann-${CANN_VERSION}"
split_root="/tmp/cann-layer-split"
mkdir -p "${split_root}/opp" "${split_root}/tools"
find "${cann_root}/opp" -mindepth 1 -maxdepth 1 -print0 | while IFS= read -r -d '' path; do
    mv "${path}" "${split_root}/opp/"
done
find "${cann_root}/tools" -mindepth 1 -maxdepth 1 -print0 | while IFS= read -r -d '' path; do
    mv "${path}" "${split_root}/tools/"
done
rmdir "${cann_root}/opp" "${cann_root}/tools" 2>/dev/null || true

# 清理
rm -rf "${STAGING_DIR}"

echo "=== Layer 5: CANN + NPU PyTorch installation complete ==="
