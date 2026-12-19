#!/usr/bin/env bash
# software: sglang_omni
# 下载纯 Python wheel 并放宽 METADATA 中的 Requires-Python (<3.13 -> >=3.11) 以适配 Python 3.13 环境
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/../../common/download/common.sh"

cache_dir="${ARTIFACT_CACHE_DIR}"
version="${ARTIFACT_VERSION}"
mkdir -p "${cache_dir}"

wheel_name="sglang_omni-${version}-py3-none-any.whl"
target="${cache_dir}/${wheel_name}"

if [ -s "${target}" ] && python3 -m zipfile -t "${target}" >/dev/null 2>&1; then
    echo "✓ Cached: ${target}"
    exit 0
fi

tmp_dir="$(mktemp -d)"
trap 'rm -rf "${tmp_dir}"' EXIT

echo "Downloading sglang_omni==${version} wheel..."
python3 -m pip download \
    --no-deps \
    --only-binary=:all: \
    -i https://mirrors.huaweicloud.com/repository/pypi/simple \
    --dest "${tmp_dir}" \
    "sglang-omni==${version}"

raw_whl="$(find "${tmp_dir}" -maxdepth 1 -name "sglang_omni-${version}-*.whl" | head -n 1)"
if [ -z "${raw_whl}" ]; then
    echo "ERROR: failed to download sglang_omni==${version}" >&2
    exit 1
fi

python3 - "${raw_whl}" "${target}" << 'PY'
import sys, zipfile, os

src, dst = sys.argv[1], sys.argv[2]
tmp_dst = dst + ".tmp"
with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(tmp_dst, "w", compression=zipfile.ZIP_DEFLATED) as zout:
    for item in zin.infolist():
        data = zin.read(item.filename)
        if item.filename.endswith(".dist-info/METADATA"):
            text = data.decode("utf-8")
            lines = []
            for line in text.splitlines():
                if line.startswith("Requires-Python:"):
                    lines.append("Requires-Python: >=3.11")
                else:
                    lines.append(line)
            data = ("\n".join(lines) + "\n").encode("utf-8")
        zout.writestr(item, data)
os.replace(tmp_dst, dst)
PY

echo "✓ Downloaded and patched for Python 3.13: ${target}"
