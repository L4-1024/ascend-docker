#!/usr/bin/env bash
# Layer 10: Latest 补丁层安装脚本
# 应用 latest.txt 中的版本更新
set -euo pipefail

REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-/tmp/requirements}"

echo "=== Layer 10: Applying latest patches ==="

# 生成 pip freeze 基线
mkdir -p /opt/requirements
/opt/mamba/envs/ascend-torch/bin/pip freeze > /opt/requirements/ascend-torch-base.txt
cp /opt/requirements/ascend-torch-base.txt /opt/requirements/python-base-base.txt
cp /opt/requirements/ascend-torch-base.txt /opt/requirements/python-npu-base.txt

# 应用 latest.txt 补丁
latest_file="${REQUIREMENTS_DIR}/latest.txt"
patch_file="/tmp/latest-requirements/all.txt"
rm -rf /tmp/latest-requirements && mkdir -p /tmp/latest-requirements
: > "${patch_file}"

if [ -s "${latest_file}" ] && grep -Ev '^\s*(#|$)' "${latest_file}" >/dev/null; then
    awk -v out="${patch_file}" '
        /^[[:space:]]*(#|$)/ { next }
        /^\[[^]]+\][[:space:]]*$/ { next }
        { print >> out }' "${latest_file}"
    if grep -Ev '^\s*(#|$)' "${patch_file}" >/dev/null; then
        uv pip install --python "/opt/mamba/envs/ascend-torch/bin/python" \
            -r "${patch_file}" \
            --exclude "${REQUIREMENTS_DIR}/exclude.txt"
        uv cache clean
    else
        echo "No latest patch requirements to install"
    fi
else
    echo "No latest patch requirements to install"
fi

# 生成最终 pip freeze
/opt/mamba/envs/ascend-torch/bin/pip freeze > /opt/requirements/ascend-torch.txt
cp /opt/requirements/ascend-torch.txt /opt/requirements/python-base.txt
cp /opt/requirements/ascend-torch.txt /opt/requirements/python-npu.txt

# 安装 smoke test 工具
mkdir -p /opt/ascend-smoke /usr/local/bin
# smoke test 文件由 Dockerfile COPY

echo "=== Layer 10: Latest patches applied ==="
