#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Zero-dependency structural validator for ascend-docker JSON configs."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
VALID_CACHE_REUSE = {"project_bound", "arch_bound", "device_bound"}
VALID_ARCHES = {"amd64", "arm64"}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate() -> list[str]:
    errors: list[str] = []

    # 1. global-config.json
    gcfg_path = ROOT / "config/global-config.json"
    gcfg = load_json(gcfg_path)
    if "image_coordinates" not in gcfg or "global_tag" not in gcfg["image_coordinates"]:
        errors.append("config/global-config.json: missing image_coordinates.global_tag")

    # 2. devices.json
    devices_path = ROOT / "config/manifests/devices.json"
    devices = load_json(devices_path)
    valid_devices = set(devices.keys())
    for dev, info in devices.items():
        for req in ("description", "cann_ops_package", "soc_version", "release_suffix", "chip", "enabled"):
            if req not in info:
                errors.append(f"config/manifests/devices.json[{dev}]: missing field '{req}'")

    # 3. architecture.json
    arch_path = ROOT / "config/manifests/architecture.json"
    arch_cfg = load_json(arch_path)
    mappings = arch_cfg.get("architecture_mappings", {})
    for expected_arch in ("amd64", "arm64"):
        if expected_arch not in mappings:
            errors.append(f"config/manifests/architecture.json: missing '{expected_arch}'")

    # 4. per-layer software.json
    for sw_path in sorted((ROOT / "config/layers").glob("*/software.json")):
        sw = load_json(sw_path)
        if not isinstance(sw, dict):
            errors.append(f"{sw_path.relative_to(ROOT)}: root must be an object")
            continue
        for pkg, meta in sw.items():
            if pkg.startswith("_"):
                continue
            if not isinstance(meta, dict):
                errors.append(f"{sw_path.relative_to(ROOT)}[{pkg}]: entry must be an object")
                continue
            if "version" not in meta:
                errors.append(f"{sw_path.relative_to(ROOT)}[{pkg}]: missing 'version'")
            cr = meta.get("cache_reuse")
            if cr is not None and cr not in VALID_CACHE_REUSE:
                errors.append(
                    f"{sw_path.relative_to(ROOT)}[{pkg}]: invalid cache_reuse '{cr}' "
                    f"(expected one of {sorted(VALID_CACHE_REUSE)})"
                )

    # 5. Layer 9 declarative manifest.json
    m_path = ROOT / "config/layers/9-ascend-release/manifest.json"
    manifest = load_json(m_path)
    for req in ("version", "python", "site_packages", "cann_root"):
        if not manifest.get(req):
            errors.append(f"config/layers/9-ascend-release/manifest.json: missing '{req}'")
    for grp in ("local_wheels_nodeps", "local_wheels_with_deps", "custom_ops"):
        for idx, item in enumerate(manifest.get(grp, [])):
            loc = f"manifest.json:{grp}[{idx}]"
            if not item.get("file"):
                errors.append(f"{loc}: missing 'file'")
            sha = item.get("sha256")
            if sha is not None and not SHA256_RE.match(sha):
                errors.append(f"{loc}: invalid sha256 '{sha}' (expected 64 lowercase hex chars)")
            for d in item.get("devices", []):
                if d not in valid_devices:
                    errors.append(f"{loc}: unknown device '{d}'")
            for a in item.get("arches", []):
                if a not in VALID_ARCHES:
                    errors.append(f"{loc}: unknown arch '{a}'")

    return errors


def main() -> int:
    errors = validate()
    if errors:
        for err in errors:
            print(f"[FAIL] {err}", file=sys.stderr)
        return 1
    print("[PASS] Config schema validation passed (global-config, manifests, software.json, layer9 manifest).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
