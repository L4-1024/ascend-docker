#!/usr/bin/env bash
# 备选版本依赖安装（通过 PYTHONPATH 按需使用，不进 mamba 主环境）
# 从 alt-versions.txt 安装指定版本的包到 /opt/pip/alt-versions 下的独立目录
set -euo pipefail

# uv 不会自动识别 conda base 环境，显式指定 mamba 解释器作为安装目标
export UV_PYTHON=/opt/mamba/bin/python

STAGE_DIR="${STAGE_DIR:-/tmp/stage}"
REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-${STAGE_DIR}/requirements}"

echo "=== Layer 6: Installing alternate (side-by-side) versions ==="

mkdir -p "/opt/pip/alt-versions"
if [ -f "${REQUIREMENTS_DIR}/alt-versions.txt" ]; then
    while IFS= read -r requirement; do
        requirement="${requirement%%#*}"
        requirement="$(echo "$requirement" | xargs)"
        [ -z "$requirement" ] && continue
        case "$requirement" in
            *==*)
                package="${requirement%%==*}"
                version="${requirement#*==}"
                ;;
            *)
                echo "alt-versions requirement must be pinned with ==: ${requirement}" >&2
                exit 1
                ;;
        esac
        uv pip install "$requirement" \
            --target="/opt/pip/alt-versions/${package}-${version}" \
            --no-cache-dir
    done < "${REQUIREMENTS_DIR}/alt-versions.txt"
    uv cache clean
fi

echo "=== Layer 6: Alternate versions installation complete ==="
