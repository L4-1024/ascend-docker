#!/usr/bin/env python3
"""Lightweight in-container smoke checks for Ascend Docker images."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


DEFAULT_CHECKS = ("cann", "npu-smi", "torch-npu", "vllm-import")
ALL_CHECKS = DEFAULT_CHECKS + ("torch-npu-device",)
DEVICE_CHECKS = {"npu-smi", "torch-npu-device"}

ASCEND_TOOLKIT_ENV = Path("/usr/local/Ascend/ascend-toolkit/set_env.sh")
ASCEND_CANN_LINK = Path("/usr/local/Ascend/cann")
ASCEND_INSTALL_INFO = Path("/etc/Ascend/ascend_cann_install.info")


@dataclass
class CheckResult:
    name: str
    status: str
    details: str
    duration: float


class SmokeFailure(RuntimeError):
    pass


def run_command(
    command: list[str],
    timeout: int,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        command,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
        env=merged_env,
        check=False,
    )


def compact_output(output: str, limit: int = 2400) -> str:
    output = output.strip()
    if len(output) <= limit:
        return output
    return output[:limit] + "\n... output truncated ..."


def require_command_success(
    command: list[str],
    timeout: int,
    env: dict[str, str] | None = None,
    compact: bool = True,
) -> str:
    try:
        completed = run_command(command, timeout=timeout, env=env)
    except subprocess.TimeoutExpired as exc:
        raise SmokeFailure(f"timed out after {timeout}s: {' '.join(command)}") from exc
    if completed.returncode != 0:
        raise SmokeFailure(
            f"exit {completed.returncode}: {' '.join(command)}\n{compact_output(completed.stdout)}"
        )
    if compact:
        return compact_output(completed.stdout)
    return completed.stdout.strip()


def check_cann(args: argparse.Namespace) -> str:
    candidates = [
        ASCEND_TOOLKIT_ENV,
        Path("/usr/local/Ascend/ascend-toolkit/latest"),
        ASCEND_INSTALL_INFO,
    ]
    missing = [str(path) for path in candidates if not path.exists()]
    if not ASCEND_CANN_LINK.exists() and not list(Path("/usr/local/Ascend").glob("cann-*")):
        missing.append("/usr/local/Ascend/cann or /usr/local/Ascend/cann-*")
    if missing:
        raise SmokeFailure("missing CANN paths: " + ", ".join(missing))

    output = require_command_success(
        [
            "bash",
            "-lc",
            (
                "set +u; "
                "source /usr/local/Ascend/ascend-toolkit/set_env.sh >/tmp/ascend-set-env.log 2>&1; "
                "printf 'ASCEND_TOOLKIT_HOME=%s\\n' \"${ASCEND_TOOLKIT_HOME:-}\"; "
                "printf 'ASCEND_OPP_PATH=%s\\n' \"${ASCEND_OPP_PATH:-}\"; "
                "test -n \"${ASCEND_TOOLKIT_HOME:-}\""
            ),
        ],
        timeout=args.timeout,
    )
    return output or "CANN layout and environment are present"


def check_npu_smi(args: argparse.Namespace) -> str:
    command = (
        "set +u; "
        "[ -f /usr/local/Ascend/ascend-toolkit/set_env.sh ] && "
        "source /usr/local/Ascend/ascend-toolkit/set_env.sh >/tmp/ascend-set-env.log 2>&1 || true; "
        "if command -v npu-smi >/dev/null 2>&1; then npu-smi info; "
        "elif [ -x /usr/local/Ascend/driver/tools/npu-smi ]; then /usr/local/Ascend/driver/tools/npu-smi info; "
        "else echo 'npu-smi not found' >&2; exit 127; fi"
    )
    return require_command_success(["bash", "-lc", command], timeout=args.timeout)


def python_json(args: argparse.Namespace, code: str, timeout: int) -> str:
    output = require_command_success([args.python, "-c", code], timeout=timeout, compact=False)
    for line in reversed(output.splitlines()):
        try:
            return json.dumps(json.loads(line), ensure_ascii=False, sort_keys=True)
        except json.JSONDecodeError:
            continue
    return compact_output(output)


def check_torch_npu(args: argparse.Namespace) -> str:
    code = r"""
import importlib.metadata as metadata
import json
import torch
import torch_npu
info = {
    "python": __import__("sys").executable,
    "torch": torch.__version__,
    "torch_npu": getattr(torch_npu, "__version__", metadata.version("torch-npu")),
    "torch_cuda": getattr(torch.version, "cuda", None),
}
print(json.dumps(info))
"""
    return python_json(args, code, timeout=args.timeout)


def check_torch_npu_device(args: argparse.Namespace) -> str:
    code = r"""
import json
import torch
import torch_npu  # noqa: F401
available = bool(torch.npu.is_available())
count = int(torch.npu.device_count())
if not available or count < 1:
    raise SystemExit(f"torch.npu is not available: available={available}, count={count}")
print(json.dumps({"torch_npu_available": available, "torch_npu_device_count": count}))
"""
    return python_json(args, code, timeout=args.timeout)


def check_vllm_import(args: argparse.Namespace) -> str:
    code = r"""
import importlib
import importlib.metadata as metadata
import json
modules = ["vllm", "vllm_ascend"]
versions = {}
for module in modules:
    importlib.import_module(module)
for dist in ["vllm", "vllm-ascend"]:
    try:
        versions[dist] = metadata.version(dist)
    except metadata.PackageNotFoundError:
        versions[dist] = "unknown"
print(json.dumps(versions))
"""
    return python_json(args, code, timeout=args.timeout)


CHECKS: dict[str, Callable[[argparse.Namespace], str]] = {
    "cann": check_cann,
    "npu-smi": check_npu_smi,
    "torch-npu": check_torch_npu,
    "torch-npu-device": check_torch_npu_device,
    "vllm-import": check_vllm_import,
}


def parse_checks(raw: str, skip_device: bool) -> list[str]:
    if raw == "default":
        checks = list(DEFAULT_CHECKS)
    elif raw == "all":
        checks = list(ALL_CHECKS)
    else:
        checks = [item.strip() for item in raw.split(",") if item.strip()]

    if skip_device:
        checks = [check for check in checks if check not in DEVICE_CHECKS]

    unknown = sorted(set(checks) - set(CHECKS))
    if unknown:
        raise SystemExit(f"unknown checks: {', '.join(unknown)}")
    return checks


def detect_default_python() -> str:
    candidates = [
        os.environ.get("ASCEND_SMOKE_PYTHON"),
        "/opt/mamba/envs/ascend-infer/bin/python",
        "/opt/mamba/envs/ascend-torch/bin/python",
        sys.executable,
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    found = shutil.which("python3") or shutil.which("python")
    if found:
        return found
    return sys.executable


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run lightweight Ascend container smoke checks.",
    )
    parser.add_argument(
        "--checks",
        default=os.environ.get("ASCEND_SMOKE_CHECKS", "default"),
        help=(
            "Comma-separated checks, 'default', or 'all'. "
            f"Available: {', '.join(ALL_CHECKS)}"
        ),
    )
    parser.add_argument("--python", default=detect_default_python())
    # Compatibility mode for image-build CI and registry scanners where /dev/davinci*
    # is intentionally not mounted. The default profile still requires npu-smi, and
    # test_container_smoke.py asserts that device checks remain enabled by default.
    parser.add_argument(
        "--skip-device",
        action="store_true",
        help="Compatibility mode for no-NPU CI: skip only checks that require a visible device.",
    )
    parser.add_argument("--timeout", type=int, default=int(os.environ.get("ASCEND_SMOKE_TIMEOUT", "60")))
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON results.")
    return parser


def run_check(name: str, args: argparse.Namespace) -> CheckResult:
    started = time.monotonic()
    try:
        details = CHECKS[name](args)
        status = "skip" if details.startswith("SKIP:") else "pass"
    except SmokeFailure as exc:
        details = str(exc)
        status = "fail"
    except Exception as exc:  # noqa: BLE001 - smoke tests should report any unexpected error.
        details = f"{type(exc).__name__}: {exc}"
        status = "fail"
    return CheckResult(name=name, status=status, details=details, duration=time.monotonic() - started)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    checks = parse_checks(args.checks, args.skip_device)

    results = [run_check(check, args) for check in checks]
    failed = [result for result in results if result.status == "fail"]

    if args.json:
        print(
            json.dumps(
                {
                    "ok": not failed,
                    "python": args.python,
                    "results": [result.__dict__ for result in results],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        for result in results:
            print(f"[{result.status.upper()}] {result.name} ({result.duration:.1f}s)")
            if result.details:
                print(result.details)
        print("ascend-container-smoke: " + ("PASS" if not failed else "FAIL"))

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
