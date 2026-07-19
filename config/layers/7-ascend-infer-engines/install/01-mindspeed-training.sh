#!/usr/bin/env bash
# software: mindspeed, mindspeed_mm
# 安装 MindSpeed 训练加速框架
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"

echo "=== Layer 7: Installing MindSpeed training frameworks ==="

export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH
export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH
set +u
source /usr/local/Ascend/ascend-toolkit/set_env.sh
set -u

# 收集 MindSpeed wheel 文件
mindspeed_wheels=()
for pattern in mindspeed-*.whl mindspeed_mm-*.whl; do
    while IFS= read -r -d '' wheel; do
        mindspeed_wheels+=("$wheel")
    done < <(find "${STAGE_DIR}" -maxdepth 1 -name "$pattern" -print0 2>/dev/null)
done

if [ ${#mindspeed_wheels[@]} -gt 0 ]; then
    uv pip install "${mindspeed_wheels[@]}" --no-deps --no-cache-dir
fi

# MindSpeed-MM evaluate extra 依赖（用于评估功能）
if [ -f "${REQUIREMENTS_DIR}/01-mindspeed-training.txt" ]; then
    uv pip install -r "${REQUIREMENTS_DIR}/01-mindspeed-training.txt" --exclude "${REQUIREMENTS_DIR}/npu-exclude.txt" --no-cache-dir
fi

uv cache clean

# 清理已安装的 wheel
for pattern in mindspeed-*.whl mindspeed_mm-*.whl; do
    find "${STAGE_DIR}" -maxdepth 1 -name "$pattern" -delete 2>/dev/null || true
done

echo "=== Layer 7: MindSpeed training frameworks installation complete ==="
