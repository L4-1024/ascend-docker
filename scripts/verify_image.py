#!/usr/bin/env python3
"""Dual-mode image verification gate for Ascend Layer 9 release images.

Modes:
  - build-cpu: Safe for CPU-only build hosts (never triggers aclInit / NPU init).
  - runtime-npu: Runs all build-cpu checks plus live Ascend NPU tensor & adapter checks.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import importlib.util
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any


def _record(results: list[dict[str, Any]], name: str, ok: bool, detail: str) -> None:
    results.append({"check": name, "ok": ok, "detail": detail})
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {name}: {detail}")


def _resolve_attr(obj: Any, attr_path: str) -> bool:
    cur = obj
    for part in attr_path.split("."):
        if not hasattr(cur, part):
            return False
        cur = getattr(cur, part)
    return True


def run_build_cpu_checks(manifest: dict[str, Any], device: str = "", arch: str = "") -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    verify = manifest.get("verify", {})

    # 1. Import & version checks
    for spec in verify.get("imports", []):
        mod_name = spec["module"]
        try:
            mod = importlib.import_module(mod_name)
            ver = getattr(mod, "__version__", "unknown")
            if "version" in spec and ver != spec["version"]:
                _record(results, f"import:{mod_name}", False, f"expected {spec['version']}, got {ver}")
                continue
            if "version_contains" in spec and spec["version_contains"] not in str(ver):
                _record(
                    results,
                    f"import:{mod_name}",
                    False,
                    f"expected substring {spec['version_contains']!r} in {ver!r}",
                )
                continue
            if "extra_import" in spec:
                importlib.import_module(spec["extra_import"])
            if "has_attr" in spec and not _resolve_attr(mod, spec["has_attr"]):
                _record(results, f"import:{mod_name}", False, f"missing attr {spec['has_attr']}")
                continue
            _record(results, f"import:{mod_name}", True, f"version={ver}")
        except Exception as exc:  # noqa: BLE001
            _record(results, f"import:{mod_name}", False, f"{type(exc).__name__}: {exc}")

    # 2. Metadata-only checks (safe on CPU-only build hosts; avoids aclInit)
    for spec in verify.get("metadata_only", []):
        dist = spec["dist"]
        try:
            ver = importlib.metadata.version(dist)
            if "version" in spec and ver != spec["version"]:
                _record(results, f"meta:{dist}", False, f"expected {spec['version']}, got {ver}")
                continue
            if "version_contains" in spec and spec["version_contains"] not in str(ver):
                _record(results, f"meta:{dist}", False, f"expected substring {spec['version_contains']!r} in {ver!r}")
                continue
            mod_spec = spec.get("module_spec")
            if mod_spec and importlib.util.find_spec(mod_spec) is None:
                _record(results, f"meta:{dist}", False, f"module spec {mod_spec!r} not found")
                continue
            missing_files = [f for f in spec.get("required_files", []) if not os.path.isfile(f)]
            if missing_files:
                _record(results, f"meta:{dist}", False, f"missing files: {missing_files}")
                continue
            _record(results, f"meta:{dist}", True, f"version={ver}")
        except Exception as exc:  # noqa: BLE001
            _record(results, f"meta:{dist}", False, f"{type(exc).__name__}: {exc}")

    # 3. Forbidden modules check
    for mod_name in verify.get("forbidden_modules", []):
        present = importlib.util.find_spec(mod_name) is not None
        _record(
            results,
            f"forbidden:{mod_name}",
            not present,
            "absent" if not present else "unexpectedly installed",
        )

    # 4. CLI checks
    for spec in verify.get("cli_checks", []):
        cmd = spec["cmd"]
        label = f"cli:{Path(cmd[0]).name}"
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=20)
            out = (proc.stdout + "\n" + proc.stderr).strip()
            ok = proc.returncode == 0 and spec.get("contains", "") in out
            _record(results, label, ok, out.splitlines()[0] if out else f"rc={proc.returncode}")
        except Exception as exc:  # noqa: BLE001
            _record(results, label, False, f"{type(exc).__name__}: {exc}")

    # 5. CANN custom operator artifacts
    opp_path = os.environ.get("ASCEND_OPP_PATH")
    if not opp_path:
        cann_root = manifest.get("cann_root", "/usr/local/Ascend/cann")
        candidate = Path(cann_root) / "opp"
        if candidate.is_dir():
            opp_path = str(candidate)
    for entry in verify.get("custom_op_vendors", []):
        if isinstance(entry, dict):
            vendor = entry["vendor"]
            if device and entry.get("devices") and device not in entry["devices"]:
                continue
            if arch and entry.get("arches") and arch not in entry["arches"]:
                continue
        else:
            vendor = entry
        if not opp_path:
            _record(results, f"op:{vendor}", False, "ASCEND_OPP_PATH not set and default opp dir missing")
            continue
        so_path = Path(opp_path) / "vendors" / vendor / "op_api" / "lib" / "libcust_opapi.so"
        cfg_path = Path(opp_path) / "vendors" / "config.ini"
        if not so_path.is_file():
            _record(results, f"op:{vendor}", False, f"missing {so_path}")
        elif not cfg_path.is_file() or vendor not in cfg_path.read_text(encoding="utf-8", errors="ignore"):
            _record(results, f"op:{vendor}", False, f"vendor not registered in {cfg_path}")
        else:
            _record(results, f"op:{vendor}", True, f"{so_path} ({so_path.stat().st_size} B)")

    return results


def run_runtime_npu_checks() -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    try:
        import torch  # type: ignore[import-not-found]
        import torch_npu  # type: ignore[import-not-found]  # noqa: F401

        avail = bool(torch.npu.is_available())
        count = int(torch.npu.device_count()) if avail else 0
        if not avail or count <= 0:
            _record(results, "npu:availability", False, f"is_available={avail}, count={count}")
            return results
        _record(results, "npu:availability", True, f"device_count={count}")

        x = torch.randn((16, 16), device="npu:0", dtype=torch.float16)
        y = torch.matmul(x, x.T)
        torch.npu.synchronize()
        _record(results, "npu:matmul", True, f"shape={tuple(y.shape)} dtype={y.dtype}")
    except Exception as exc:  # noqa: BLE001
        _record(results, "npu:runtime", False, f"{type(exc).__name__}: {exc}")

    try:
        import device_adapter  # type: ignore[import-not-found]  # noqa: F401

        _record(results, "npu:device_adapter", True, "imported cleanly on NPU")
    except Exception as exc:  # noqa: BLE001
        _record(results, "npu:device_adapter", False, f"{type(exc).__name__}: {exc}")

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Ascend Layer 9 image integrity.")
    parser.add_argument(
        "--mode",
        choices=("build-cpu", "runtime-npu"),
        default="build-cpu",
        help="Verification mode (default: build-cpu).",
    )
    parser.add_argument(
        "--manifest",
        default="/opt/smoke-tests/9-ascend-release/manifest.json",
        help="Path to Layer 9 manifest.json.",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON summary.")
    parser.add_argument(
        "--device",
        default=os.environ.get("ASCEND_IMAGE_DEVICE", ""),
        help="Target device variant (e.g. a2, a3, a5) for scoped checks.",
    )
    parser.add_argument(
        "--arch",
        default="",
        help="Target arch (amd64/arm64) for scoped checks.",
    )
    args = parser.parse_args()

    manifest_path = Path(args.manifest)
    if not manifest_path.is_file():
        print(f"ERROR: manifest not found: {manifest_path}", file=sys.stderr)
        return 2

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    arch = args.arch or ("arm64" if platform.machine() in ("aarch64", "arm64") else "amd64")
    device = args.device or manifest.get("device", "")
    results = run_build_cpu_checks(manifest, device=device, arch=arch)
    if args.mode == "runtime-npu":
        results.extend(run_runtime_npu_checks())

    failed = [r for r in results if not r["ok"]]
    if args.as_json:
        print(json.dumps({"mode": args.mode, "passed": len(failed) == 0, "results": results}, ensure_ascii=False, indent=2))
    else:
        print(f"Summary ({args.mode}): {len(results) - len(failed)}/{len(results)} checks passed.")

    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
