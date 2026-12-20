#!/usr/bin/env bash
set -euxo pipefail
export MAX_JOBS=3
export CMAKE_BUILD_PARALLEL_LEVEL=3

set +u
source /usr/local/Ascend/ascend-toolkit/set_env.sh
set -u

python -m pip install --no-cache-dir "cmake>=3.26" ninja pybind11 wheel

cd "${SOURCE_DIR}/app/zbal/src/python"
rm -rf build dist zbal.* ../../build ../../output
python setup.py clean --all

python - <<'PY'
from pathlib import Path

setup_py = Path("setup.py")
text = setup_py.read_text()
text = text.replace("-hno-unused-parameter", "-Wno-unused-parameter")
text = text.replace("-lno-unused-function", "-Wno-unused-function")
# Ubuntu 24.04 ld defaults to --as-needed; opapi/nnopbase must follow static archives
# zbal_core/zbal_kernel so op::PlatformInfo::GetSocVersion is resolved at runtime.
old_libs = 'libraries = ["torch", "torch_npu", "c10", "torch_python", "opapi", "zbal_core", "zbal_kernel"]'
new_libs = 'libraries = ["torch", "torch_npu", "c10", "torch_python", "zbal_core", "zbal_kernel", "opapi", "nnopbase"]'
if old_libs in text:
    text = text.replace(old_libs, new_libs, 1)
    print("Patched zbal setup.py library link order (+nnopbase after static libs)")
else:
    raise RuntimeError("Expected libraries line not found in zbal setup.py")
setup_py.write_text(text)
PY


python - <<'PY2'
from pathlib import Path
dma_cpp = Path("../csrc/adaptor/pytorch_npu/zbal_pytorch_c10_dma.cpp")
if dma_cpp.exists():
    text = dma_cpp.read_text()
    old = (
        "            auto active_pool = MemPoolContext::getActiveMemPool();\n"
        "            if (active_pool && active_pool->allocator() && p.pool->owner_PrivatePool) {\n"
        "                ptr = active_pool->allocator()->raw_alloc(size);\n"
        "                p.err = ptr ? ACL_ERROR_NONE : zbal::Z_ERROR_ALLOC;\n"
        "            } else {"
    )
    new = (
        "            // PyTorch 2.13 removed c10_npu::MemPoolContext::getActiveMemPool()\n"
        "            if (false) {\n"
        "                p.err = zbal::Z_ERROR_ALLOC;\n"
        "            } else {"
    )
    if old in text:
        dma_cpp.write_text(text.replace(old, new, 1))
        print("Patched zbal_pytorch_c10_dma.cpp for PyTorch 2.13")
    else:
        raise RuntimeError("MemPoolContext block not found in zbal_pytorch_c10_dma.cpp")
PY2

python setup.py bdist_wheel

wheel_path="$(find dist -maxdepth 1 -name 'memfabric_zbal-*.whl' | head -n 1)"
test -n "${wheel_path}"
python_tag="$(python - <<'PY'
import sys
print(f"cp{sys.version_info.major}{sys.version_info.minor}")
PY
)"
case "$(basename "${wheel_path}")" in
    *-"${python_tag}"-"${python_tag}"-*) ;;
    *)
        echo "memfabric_zbal wheel does not match current Python ABI ${python_tag}: ${wheel_path}" >&2
        exit 1
        ;;
esac


python - "${wheel_path}" <<'PY3'
import subprocess, sys, tempfile, zipfile
from pathlib import Path

whl = sys.argv[1]
with tempfile.TemporaryDirectory() as td:
    with zipfile.ZipFile(whl) as zf:
        so_members = [m for m in zf.namelist() if m.endswith(".so") and "zbal_" in m]
        assert so_members, f"No zbal_*.so found in {whl}"
        for m in so_members:
            extracted = Path(zf.extract(m, td))
            out = subprocess.check_output(["readelf", "-d", str(extracted)], text=True)
            if "libnnopbase.so" not in out and "libopapi.so" not in out:
                raise RuntimeError(f"{m} missing CANN opapi/nnopbase DT_NEEDED:\n{out}")
            print(f"Verified DT_NEEDED for {m}: CANN opapi/nnopbase linked")
PY3

cp -v "${wheel_path}" "${OUT_DIR}/"
