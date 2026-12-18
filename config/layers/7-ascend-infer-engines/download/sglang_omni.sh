#!/usr/bin/env bash
set -euo pipefail

source "${PROJECT_ROOT}/config/layers/common/download.sh"

cache_dir="${ARTIFACT_CACHE_DIR}"
mkdir -p "$cache_dir"

wheel="sglang_omni-${ARTIFACT_VERSION}-py3-none-any.whl"
target="${cache_dir}/${wheel}"
index_url="$(artifact_url "${DOWNLOAD_URL_TEMPLATE}")"

# 从 PyPI simple index 解析精确 wheel 链接并下载
whl_url="$(python3 - "$index_url" "$wheel" <<'PY'
import re, sys, urllib.request
from urllib.parse import urljoin

index_url, wheel = sys.argv[1], sys.argv[2]
html = urllib.request.urlopen(index_url, timeout=30).read().decode("utf-8", errors="ignore")
m = re.search(r'href="([^"]*' + re.escape(wheel) + r'[^"]*)"', html)
if not m:
    raise SystemExit(f"wheel {wheel} not found in {index_url}")
print(urljoin(index_url, m.group(1)))
PY
)"

download_wheel "$whl_url" "$target"

# sglang-omni 0.3.0 上游元数据声明 Requires-Python: <3.13,>=3.11，
# 放宽为 >=3.11 以支持容器内 Python 3.13（配合 --no-deps 安装，避免拉取 CUDA 13 依赖）。
python3 - "$target" <<'PY'
import base64, hashlib, os, sys, tempfile, zipfile

whl_path = sys.argv[1]
with zipfile.ZipFile(whl_path, "r") as zin:
    names = zin.namelist()
    meta_name = next((n for n in names if n.endswith(".dist-info/METADATA")), None)
    record_name = next((n for n in names if n.endswith(".dist-info/RECORD")), None)
    if not meta_name:
        sys.exit(0)
    meta_bytes = zin.read(meta_name)
    meta_text = meta_bytes.decode("utf-8")
    if "Requires-Python: <3.13,>=3.11" not in meta_text:
        sys.exit(0)
    new_meta_bytes = meta_text.replace("Requires-Python: <3.13,>=3.11", "Requires-Python: >=3.11").encode("utf-8")

    fd, tmp_path = tempfile.mkstemp(suffix=".whl", dir=os.path.dirname(whl_path))
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                if item.filename == meta_name:
                    zout.writestr(item, new_meta_bytes)
                elif item.filename == record_name:
                    digest = base64.urlsafe_b64encode(hashlib.sha256(new_meta_bytes).digest()).rstrip(b"=").decode("ascii")
                    lines = []
                    for line in zin.read(record_name).decode("utf-8").splitlines():
                        if line.startswith(meta_name + ","):
                            lines.append(f"{meta_name},sha256={digest},{len(new_meta_bytes)}")
                        else:
                            lines.append(line)
                    zout.writestr(item, ("
".join(lines) + "
").encode("utf-8"))
                else:
                    zout.writestr(item, zin.read(item.filename))
        os.replace(tmp_path, whl_path)
        print(f"Patched Requires-Python in {whl_path} for Python 3.13 compatibility")
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
PY

find "${cache_dir}" -maxdepth 1 -type f -name 'sglang_omni-*.whl' ! -name "$wheel" -delete
