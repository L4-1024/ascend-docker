#!/usr/bin/env bash
# software: mindspeed, mindspeed_mm, mindie_sd
# 安装 MindSpeed + MindSpeed-MM + MindIE-SD 训练框架 wheel 及依赖
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"
PYTHON_VERSION="${PYTHON_VERSION:?PYTHON_VERSION is required}"

echo "=== Layer 7: Installing training frameworks (MindSpeed/MindIE) ==="

export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH
export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH
set +u
source /usr/local/Ascend/ascend-toolkit/set_env.sh
set -u

mindspeed_mm_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name 'mindspeed_mm-*.whl' | head -n 1)
uv pip install "${STAGE_DIR}"/mindspeed-*.whl "${mindspeed_mm_wheel}" "${STAGE_DIR}"/mindiesd-*.whl \
    --no-deps --no-cache-dir
uv pip install portalocker==2.8.2 rich==13.7.1 xlsxwriter==3.2.0 openpyxl==3.1.5 --no-cache-dir
uv cache clean
rm -f "${STAGE_DIR}"/mindspeed-*.whl "${STAGE_DIR}"/mindspeed_mm-*.whl "${STAGE_DIR}"/mindiesd-*.whl

chmod 640 "/opt/mamba/lib/python${PYTHON_VERSION}/site-packages/mindiesd/plugin/libPTAExtensionOPS.so"

echo "=== Layer 7: Training frameworks installation complete ==="
