#!/usr/bin/env bash
# software: (无，latest 补丁层)
# 应用 latest.txt 中的版本更新 + 生成 pip freeze 基线
set -euo pipefail

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"

echo "=== Layer 10: Applying latest patches ==="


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
        uv pip install --python "/opt/mamba/bin/python" \
            -r "${patch_file}" \
            --exclude "${REQUIREMENTS_DIR}/npu-exclude.txt"
        uv cache clean
    else
        echo "No latest patch requirements to install"
    fi
else
    echo "No latest patch requirements to install"
fi

# 生成最终 pip freeze
mkdir -p /opt/pip
/opt/mamba/bin/pip freeze > /opt/pip/pip.txt

# 安装 smoke test 工具
mkdir -p /opt/smoke-tests /usr/local/bin
# smoke test 脚本由 Dockerfile COPY 到 /opt/smoke-tests/

echo "=== Layer 10: Latest patches applied ==="
