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

# 使用 find 收集所有匹配的 wheel 文件
training_wheels=()
for pattern in mindspeed-*.whl mindspeed_mm-*.whl mindiesd-*.whl; do
    while IFS= read -r -d '' wheel; do
        training_wheels+=("$wheel")
    done < <(find "${STAGE_DIR}" -maxdepth 1 -name "$pattern" -print0 2>/dev/null)
done

if [ ${#training_wheels[@]} -gt 0 ]; then
    uv pip install "${training_wheels[@]}" --no-deps --no-cache-dir
fi

uv pip install portalocker==2.8.2 rich==13.7.1 xlsxwriter==3.2.0 openpyxl==3.1.5 --no-cache-dir
uv cache clean

# 清理已安装的 wheel
for pattern in mindspeed-*.whl mindspeed_mm-*.whl mindiesd-*.whl; do
    find "${STAGE_DIR}" -maxdepth 1 -name "$pattern" -delete 2>/dev/null || true
done

chmod 640 "/opt/mamba/lib/python${PYTHON_VERSION}/site-packages/mindiesd/plugin/libPTAExtensionOPS.so"

echo "=== Layer 7: Training frameworks installation complete ==="
