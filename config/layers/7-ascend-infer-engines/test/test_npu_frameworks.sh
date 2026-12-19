#!/usr/bin/env bash
# Layer 7 smoke test: NPU inference frameworks
set -euo pipefail

# 加载 CANN / ATB 运行时库路径（避免 torch_npu 缺少 libhccl.so）
set +u
[ -f /usr/local/Ascend/ascend-toolkit/set_env.sh ] && source /usr/local/Ascend/ascend-toolkit/set_env.sh
[ -f /usr/local/Ascend/nnal/atb/set_env.sh ] && source /usr/local/Ascend/nnal/atb/set_env.sh
set -u

PYTHON="/opt/mamba/bin/python"

echo "=== Layer 7: Testing NPU inference frameworks ==="

$PYTHON - << 'PY'
import glob
import importlib
import importlib.metadata
import importlib.util
import subprocess
import sys

HAS_NPU = bool(glob.glob("/dev/davinci[0-9]*"))
print(f"NPU device present: {HAS_NPU}")

# 包名到导入名的映射（如果不同）
IMPORT_MAP = {
    "triton_ascend": "triton",
    "onnxruntime_cann": "onnxruntime",
    "memfabric_zbal": "zbal",
}

# 导入阶段即调用 acl/SoC 探测或依赖实机 NPU 驱动的包：
# 无 NPU 设备时走 metadata + find_spec 校验，避免在 CPU 构建机触发 SIGABRT/aclInit 报错；
# 有 NPU 设备时在独立子进程中执行完整导入（先 import torch_npu 确保动态库就绪）。
NPU_RUNTIME_PACKAGES = {
    "memfabric_zbal",
    "sgl_kernel_npu",
    "deep_ep",
    "mindiesd",
}

packages = [
    "mindspeed",
    "mindspeed_mm",
    "mindstudio_insight_jupyterlab",
    "triton_ascend",
    "onnxruntime_cann",
    "sglang_router",
    "ml_dtypes",
    "msguard",
    "outlines_core",
    "mooncake",
    "memfabric_zbal",
    "arctic_inference",
    "quart",
    "sglang",
    "sglang_omni",
    "sgl_kernel_npu",
    "deep_ep",
    "mindiesd",
    "ms_service_profiler",
]


def get_version_from_pip(package_name: str) -> str | None:
    for candidate in (package_name, package_name.replace("_", "-")):
        try:
            return importlib.metadata.version(candidate)
        except importlib.metadata.PackageNotFoundError:
            continue
    return None


failed = []
for pkg in packages:
    import_name = IMPORT_MAP.get(pkg, pkg)

    if pkg in NPU_RUNTIME_PACKAGES and not HAS_NPU:
        spec = importlib.util.find_spec(import_name)
        ver = get_version_from_pip(pkg)
        if spec is None and ver is None:
            print(f"❌ {pkg}: package not found")
            failed.append(pkg)
        else:
            print(f"✅ {pkg}: {ver or 'installed'} (installed; live import skipped without NPU device)")
        continue

    preload = "import torch, torch_npu; " if pkg in NPU_RUNTIME_PACKAGES else ""
    code = (
        f"{preload}import importlib; "
        f"m = importlib.import_module({import_name!r}); "
        f"print('__SMOKE_VER__:' + str(getattr(m, '__version__', '') or ''))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode == 0:
        ver_lines = [line.split("__SMOKE_VER__:", 1)[1].strip() for line in proc.stdout.splitlines() if "__SMOKE_VER__:" in line]
        version = ver_lines[-1] if ver_lines else ""
        if not version or version == "unknown":
            version = get_version_from_pip(pkg) or "installed"
        print(f"✅ {pkg}: {version}")
    else:
        err_tail = (proc.stderr or proc.stdout).strip().splitlines()
        detail = err_tail[-1] if err_tail else f"exit code {proc.returncode}"
        print(f"❌ {pkg}: {detail}")
        failed.append(pkg)

if failed:
    print(f"Failed packages: {failed}")
    sys.exit(1)
PY

# pip check
echo "--- pip check ---"
$PYTHON -m pip check 2>&1 | head -10 || true

echo "=== Layer 7: NPU inference frameworks OK ==="
