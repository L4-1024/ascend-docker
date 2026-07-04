#!/usr/bin/env bash
# software: cann_device_ops
# 安装设备特定 CANN 算子 .run 文件
set -euo pipefail

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
CANN_VERSION="${CANN_VERSION:?CANN_VERSION is required}"
CANN_OPS_PACKAGE="${CANN_OPS_PACKAGE:?CANN_OPS_PACKAGE is required}"

echo "=== Layer 9: Installing device CANN ops (${CANN_OPS_PACKAGE}) ==="

# CANN .run 安装器内部调用 pip，屏蔽 root 用户警告
export PIP_ROOT_USER_ACTION=ignore

# 设置 CANN 环境
export ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest
export ASCEND_NNAE_HOME=/usr/local/Ascend/ascend-toolkit/latest
set +u
source /usr/local/Ascend/ascend-toolkit/set_env.sh
set -u

# 安装设备 ops
ops_run="$(find "${STAGE_DIR}" -maxdepth 1 -name "${CANN_OPS_PACKAGE}_${CANN_VERSION}_linux-*.run" | head -n 1)"
test -n "${ops_run}"
bash "${ops_run}" --install --force --nox11 --quiet --install-for-all

echo "=== Layer 9: Device CANN ops installation complete ==="
