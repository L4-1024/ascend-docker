#!/usr/bin/env bash
# software: vllm_ascend (device_bound: A2/A3/A5 各自安装匹配设备算子的 wheel)
set -euo pipefail

export UV_PYTHON=/opt/mamba/bin/python
STAGE_DIR="${STAGE_DIR:-/tmp/stage}"

echo "=== Layer 8: Installing device-specific vLLM-Ascend ==="

vllm_ascend_wheel=$(find "${STAGE_DIR}" -maxdepth 1 -name "vllm_ascend-*.whl" | head -n 1 || true)
if [ -z "${vllm_ascend_wheel}" ]; then
    echo "ERROR: vllm_ascend wheel not found in ${STAGE_DIR}" >&2
    exit 1
fi

uv pip install "${vllm_ascend_wheel}" --no-deps

# vllm-ascend pow 兼容性补丁
site_packages="$(/opt/mamba/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
pow_files="$(grep -RIl 'triton\.language\.extra\.ascend\.libdevice\.pow' "${site_packages}/vllm_ascend" || true)"
if [ -n "${pow_files}" ]; then
    printf "%s\n" "${pow_files}" | xargs sed -i 's/triton\.language\.extra\.ascend\.libdevice\.pow/triton.language.extra.libdevice.pow/g'
fi

# 兜底修补：防止 vllm_ascend 中顶层无条件 `from fla_npu ... import ...` 在未安装 fla_npu 时导致 DiffusionWorker 启动崩溃
/opt/mamba/bin/python - "${site_packages}/vllm_ascend" << 'PYEOF'
import pathlib, re, sys

root = pathlib.Path(sys.argv[1])
if not root.is_dir():
    sys.exit(0)

for pyfile in root.rglob("*.py"):
    txt = pyfile.read_text(encoding="utf-8", errors="ignore")
    if "from fla_npu" not in txt:
        continue
    lines = txt.splitlines(keepends=True)
    new_lines = []
    changed = False
    i = 0
    while i < len(lines):
        line = lines[i]
        # Only wrap unindented (top-level) `from fla_npu... import ...`
        if re.match(r"^from\s+fla_npu\b", line):
            block = [line]
            if "(" in line and ")" not in line:
                i += 1
                while i < len(lines):
                    block.append(lines[i])
                    if ")" in lines[i]:
                        break
                    i += 1
            new_lines.append("try:\n")
            for bl in block:
                new_lines.append("    " + bl)
            new_lines.append("except ImportError:\n    pass\n")
            changed = True
        else:
            new_lines.append(line)
        i += 1
    if changed:
        pyfile.write_text("".join(new_lines), encoding="utf-8")
        print(f"Patched top-level fla_npu import in {pyfile}")
PYEOF

echo "=== Layer 8: vLLM-Ascend installation complete ==="
