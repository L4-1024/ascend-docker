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

cp -v "${wheel_path}" "${OUT_DIR}/"
