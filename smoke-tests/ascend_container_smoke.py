#!/usr/bin/env python3
"""Lightweight in-container smoke checks for Ascend Docker images.

Unified entry point that runs built-in checks (CANN, npu-smi, torch-npu,
vllm-import) and discovers per-layer shell test scripts from /opt/smoke-tests/.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


DEFAULT_CHECKS = ("cann", "npu-smi", "torch-npu", "vllm-import")
ALL_CHECKS = DEFAULT_CHECKS + ("torch-npu-device",)
DEVICE_CHECKS = {"npu-smi", "torch-npu-device"}

ASCEND_TOOLKIT_ENV = Path("/usr/local/Ascend/ascend-toolkit/set_env.sh")
ASCEND_CANN_LINK = Path("/usr/local/Ascend/cann")
ASCEND_INSTALL_INFO = Path("/etc/Ascend/ascend_cann_install.info")

SMOKE_TESTS_ROOT = Path(os.environ.get("ASCEND_SMOKE_TESTS_ROOT", "/opt/smoke-tests"))


@dataclass
class CheckResult:
    name: str
    status: str
    details: str
    duration: float
    category: str = "builtin"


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


# ---------------------------------------------------------------------------
# Built-in checks
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Per-layer shell test discovery and execution
# ---------------------------------------------------------------------------

_LAYER_DIR_PATTERN = re.compile(r"^(\d+)-")


def _layer_sort_key(dirname: str) -> tuple[int, str]:
    """Sort layer directories by numeric prefix, then alphabetically."""
    match = _LAYER_DIR_PATTERN.match(dirname)
    if match:
        return (int(match.group(1)), dirname)
    return (999, dirname)


def discover_layer_tests(
    root: Path = SMOKE_TESTS_ROOT,
    layers: list[str] | None = None,
) -> list[tuple[str, list[Path]]]:
    """Discover per-layer test scripts under *root*.

    Returns a list of ``(layer_name, [script_paths])`` sorted by numeric layer
    prefix.  If *layers* is given, only those layer names (or numeric prefixes)
    are included.
    """
    if not root.is_dir():
        return []

    entries: list[tuple[str, list[Path]]] = []
    for child in sorted(root.iterdir(), key=lambda p: _layer_sort_key(p.name)):
        if not child.is_dir():
            continue
        scripts = sorted(child.glob("*.sh"))
        if not scripts:
            continue
        entries.append((child.name, scripts))

    if layers:
        wanted = set(layers)
        filtered = []
        for name, scripts in entries:
            match = _LAYER_DIR_PATTERN.match(name)
            numeric = match.group(1) if match else None
            if name in wanted or (numeric and numeric in wanted):
                filtered.append((name, scripts))
        entries = filtered

    return entries


def run_layer_script(script: Path, timeout: int) -> tuple[int, str]:
    """Run a single shell test script, returning ``(returncode, output)``."""
    try:
        completed = subprocess.run(
            ["bash", str(script)],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
        return completed.returncode, compact_output(completed.stdout, limit=4000)
    except subprocess.TimeoutExpired:
        return 1, f"timed out after {timeout}s: {script}"
    except Exception as exc:
        return 1, f"{type(exc).__name__}: {exc}"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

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
        "/opt/mamba/bin/python",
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
        description="Run Ascend container smoke checks and per-layer tests.",
    )
    parser.add_argument(
        "--checks",
        default=os.environ.get("ASCEND_SMOKE_CHECKS", "default"),
        help=(
            "Comma-separated built-in checks, 'default', 'all', or 'none'. "
            f"Available: {', '.join(ALL_CHECKS)}"
        ),
    )
    parser.add_argument("--python", default=detect_default_python())
    parser.add_argument(
        "--skip-device",
        action="store_true",
        help="Skip checks that require a visible NPU device.",
    )
    parser.add_argument(
        "--layers",
        nargs="*",
        default=None,
        help="Run only specific layer tests (by name or number). Default: all layers.",
    )
    parser.add_argument(
        "--skip-layers",
        action="store_true",
        help="Skip per-layer shell tests; run only built-in checks.",
    )
    parser.add_argument(
        "--tests-root",
        default=str(SMOKE_TESTS_ROOT),
        help=f"Root directory for per-layer test scripts (default: {SMOKE_TESTS_ROOT}).",
    )
    parser.add_argument("--timeout", type=int, default=int(os.environ.get("ASCEND_SMOKE_TIMEOUT", "120")))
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
    except Exception as exc:  # noqa: BLE001
        details = f"{type(exc).__name__}: {exc}"
        status = "fail"
    return CheckResult(name=name, status=status, details=details, duration=time.monotonic() - started)


def run_layer_tests(
    args: argparse.Namespace,
    tests_root: Path,
) -> list[CheckResult]:
    """Discover and run per-layer shell tests, returning CheckResult list."""
    layers = discover_layer_tests(tests_root, layers=args.layers)
    results: list[CheckResult] = []

    if not layers:
        return results

    for layer_name, scripts in layers:
        for script in scripts:
            test_label = f"{layer_name}/{script.name}"
            started = time.monotonic()
            returncode, output = run_layer_script(script, timeout=args.timeout)
            duration = time.monotonic() - started

            if returncode == 0:
                status = "pass"
            else:
                status = "fail"

            results.append(CheckResult(
                name=test_label,
                status=status,
                details=output if status == "fail" else compact_output(output, limit=500),
                duration=duration,
                category="layer",
            ))

    return results


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    tests_root = Path(args.tests_root)
    all_results: list[CheckResult] = []

    # --- Phase 1: built-in checks ---
    if args.checks != "none":
        checks = parse_checks(args.checks, args.skip_device)
        for check in checks:
            all_results.append(run_check(check, args))

    # --- Phase 2: per-layer shell tests ---
    if not args.skip_layers:
        layer_results = run_layer_tests(args, tests_root)
        all_results.extend(layer_results)

    failed = [r for r in all_results if r.status == "fail"]
    builtin_results = [r for r in all_results if r.category == "builtin"]
    layer_results_list = [r for r in all_results if r.category == "layer"]

    if args.json:
        print(
            json.dumps(
                {
                    "ok": not failed,
                    "python": args.python,
                    "builtin": [r.__dict__ for r in builtin_results],
                    "layers": [r.__dict__ for r in layer_results_list],
                    "results": [r.__dict__ for r in all_results],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        # Print built-in checks
        if builtin_results:
            print("=" * 50)
            print("  Built-in Checks")
            print("=" * 50)
            for result in builtin_results:
                icon = "✅" if result.status == "pass" else "❌" if result.status == "fail" else "⏭️"
                print(f"  {icon} [{result.status.upper()}] {result.name} ({result.duration:.1f}s)")
                if result.status == "fail" and result.details:
                    for line in result.details.splitlines()[:10]:
                        print(f"      {line}")
            print()

        # Print layer tests
        if layer_results_list:
            # Group by layer name
            current_layer = None
            for result in layer_results_list:
                layer_name = result.name.split("/")[0]
                if layer_name != current_layer:
                    current_layer = layer_name
                    print("-" * 50)
                    print(f"  Layer: {layer_name}")
                    print("-" * 50)
                icon = "✅" if result.status == "pass" else "❌" if result.status == "fail" else "⏭️"
                script_name = result.name.split("/", 1)[1] if "/" in result.name else result.name
                print(f"  {icon} [{result.status.upper()}] {script_name} ({result.duration:.1f}s)")
                if result.status == "fail" and result.details:
                    for line in result.details.splitlines()[-10:]:
                        print(f"      {line}")
            print()

        # Summary
        builtin_passed = sum(1 for r in builtin_results if r.status == "pass")
        builtin_failed = sum(1 for r in builtin_results if r.status == "fail")
        layer_passed = sum(1 for r in layer_results_list if r.status == "pass")
        layer_failed = sum(1 for r in layer_results_list if r.status == "fail")

        print("=" * 50)
        print("  Summary")
        print("=" * 50)
        print(f"  Built-in:  {builtin_passed} passed, {builtin_failed} failed")
        print(f"  Layers:    {layer_passed} passed, {layer_failed} failed")
        print(f"  Total:     {builtin_passed + layer_passed} passed, {builtin_failed + layer_failed} failed")
        print()
        overall = "PASS" if not failed else "FAIL"
        print(f"ascend-container-smoke: {overall}")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
