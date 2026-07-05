#!/usr/bin/env python3
"""Lightweight in-container smoke checks for Ascend Docker images.

Unified entry point that discovers and runs per-layer shell test scripts
from /opt/smoke-tests/. Each layer places its test scripts under
/opt/smoke-tests/<layer-name>/*.sh, and this runner executes them in
layer-number order with real-time output streaming.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path


SMOKE_TESTS_ROOT = Path(os.environ.get("ASCEND_SMOKE_TESTS_ROOT", "/opt/smoke-tests"))

_LAYER_DIR_PATTERN = re.compile(r"^(\d+)-")


@dataclass
class CheckResult:
    name: str
    status: str
    duration: float


def _layer_sort_key(dirname: str) -> tuple[int, str]:
    match = _LAYER_DIR_PATTERN.match(dirname)
    if match:
        return (int(match.group(1)), dirname)
    return (999, dirname)


def discover_layer_tests(
    root: Path = SMOKE_TESTS_ROOT,
    layers: list[str] | None = None,
) -> list[tuple[str, list[Path]]]:
    """Discover per-layer test scripts under *root*.

    Returns ``(layer_name, [script_paths])`` sorted by numeric layer prefix.
    If *layers* is given, only matching layer names or numeric prefixes are included.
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


def run_layer_script(script: Path, timeout: int) -> int:
    """Run a single shell test script with real-time output. Returns returncode."""
    try:
        return subprocess.run(
            ["bash", str(script)],
            timeout=timeout,
            check=False,
        ).returncode
    except subprocess.TimeoutExpired:
        print(f"  ⏰ timed out after {timeout}s: {script}", flush=True)
        return 1
    except Exception as exc:
        print(f"  ❌ {type(exc).__name__}: {exc}", flush=True)
        return 1


def run_one_test(layer_name: str, script: Path, timeout: int) -> CheckResult:
    started = time.monotonic()
    returncode = run_layer_script(script, timeout=timeout)
    duration = time.monotonic() - started
    return CheckResult(
        name=f"{layer_name}/{script.name}",
        status="pass" if returncode == 0 else "fail",
        duration=duration,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run Ascend container per-layer smoke tests.",
    )
    parser.add_argument(
        "--layers",
        nargs="*",
        default=None,
        help="Run only specific layer tests (by name or number). Default: all layers.",
    )
    parser.add_argument(
        "--tests-root",
        default=str(SMOKE_TESTS_ROOT),
        help=f"Root directory for per-layer test scripts (default: {SMOKE_TESTS_ROOT}).",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=int(os.environ.get("ASCEND_SMOKE_TIMEOUT", "120")),
    )
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON results.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    tests_root = Path(args.tests_root)
    layers = discover_layer_tests(tests_root, layers=args.layers)

    results: list[CheckResult] = []
    for layer_name, scripts in layers:
        if not args.json:
            print("-" * 50, flush=True)
            print(f"  Layer: {layer_name}", flush=True)
            print("-" * 50, flush=True)

        for script in scripts:
            if not args.json:
                print(f"\n>>> {script.name}", flush=True)

            result = run_one_test(layer_name, script, timeout=args.timeout)
            results.append(result)

            if not args.json:
                icon = "✅" if result.status == "pass" else "❌"
                print(f"{icon} {result.status.upper()} ({result.duration:.1f}s)", flush=True)

    failed = [r for r in results if r.status == "fail"]

    if args.json:
        print(json.dumps({
            "ok": not failed,
            "results": [r.__dict__ for r in results],
        }, ensure_ascii=False, indent=2))
    else:
        if results:
            print()
            passed = sum(1 for r in results if r.status == "pass")
            print("=" * 50)
            print(f"  Total: {passed} passed, {len(failed)} failed")
            print("=" * 50)
        else:
            print("No layer tests found under", tests_root)

        overall = "PASS" if not failed else "FAIL"
        print(f"ascend-container-smoke: {overall}")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
