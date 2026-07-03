#!/usr/bin/env bash
# 多版本依赖安装（通过 PYTHONPATH 使用）
# 从 multi-version.txt 安装指定版本的包到独立目录
set -euo pipefail

# Activate conda base environment for uv pip
source /opt/mamba/etc/profile.d/conda.sh && conda activate base

REQUIREMENTS_DIR="${REQUIREMENTS_DIR:-/tmp/requirements}"

echo "=== Layer 6: Installing multi-version dependencies ==="

mkdir -p "/workspace/pypi-multi-version"
if [ -f "${REQUIREMENTS_DIR}/multi-version.txt" ]; then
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
                echo "multi-version requirement must be pinned with ==: ${requirement}" >&2
                exit 1
                ;;
        esac
        uv pip install "$requirement" \
            --target="/workspace/pypi-multi-version/${package}-${version}" \
            --no-cache-dir
    done < "${REQUIREMENTS_DIR}/multi-version.txt"
    uv cache clean
fi

echo "=== Layer 6: Multi-version dependencies installation complete ==="
