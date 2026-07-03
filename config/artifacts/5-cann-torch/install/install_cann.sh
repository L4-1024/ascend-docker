#!/usr/bin/env bash
# software: cann_common
# 安装 CANN toolkit + NNAL .run 文件
set -euo pipefail

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
CANN_VERSION="${CANN_VERSION:?CANN_VERSION is required}"
TARGETARCH="${TARGETARCH:?TARGETARCH is required}"

echo "=== Layer 5: Installing CANN ${CANN_VERSION} toolkit + NNAL ==="

# CANN .run 安装器内部调用 pip，屏蔽 root 用户警告
export PIP_ROOT_USER_ACTION=ignore

install_run() {
    local run_path="$1"; shift
    test -f "$run_path"
    bash "$run_path" --install --force --nox11 --quiet --install-for-all "$@"
}

# 安装 toolkit
install_run "${STAGE_DIR}/Ascend-cann-toolkit_${CANN_VERSION}_linux-${TARGETARCH}.run"
ln -s /usr/local/Ascend/cann-${CANN_VERSION} /usr/local/Ascend/cann

# 设置环境变量以便 NNAL 安装检测 ATB
export ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest
export ASCEND_NNAE_HOME=/usr/local/Ascend/ascend-toolkit/latest

# 临时禁用 unbound variable 检查，因为 set_env.sh 可能引用未设置的变量
set +u
source /usr/local/Ascend/ascend-toolkit/set_env.sh
set -u

# 安装 NNAL
install_run "${STAGE_DIR}/Ascend-cann-nnal_${CANN_VERSION}_linux-${TARGETARCH}.run"


echo "=== Layer 5: CANN toolkit + NNAL installation complete ==="
