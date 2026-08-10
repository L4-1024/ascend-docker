#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Architecture mapping and cache path computation."""
import os
import re
import json

from build_system.artifacts.env import resolve_env_var

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))

_ARCHITECTURE_CONFIG_PATH = os.path.join(PROJECT_ROOT, "config", "manifests", "architecture.json")
_DEVICES_CONFIG_PATH = os.path.join(PROJECT_ROOT, "config", "manifests", "devices.json")

with open(_ARCHITECTURE_CONFIG_PATH, encoding="utf-8") as _f:
    ARCHITECTURE_MAPPINGS = json.load(_f)["architecture_mappings"]

with open(_DEVICES_CONFIG_PATH, encoding="utf-8") as _f:
    DEVICES = json.load(_f)


def cpu_to_container_arch(cpu_arch):
    """Return Docker TARGETARCH name for a CPU architecture name."""
    for mapping in ARCHITECTURE_MAPPINGS.values():
        if mapping["cpu"] == cpu_arch:
            return mapping["container"]
    return cpu_arch


def container_to_cpu_arch(container_arch):
    """Return CPU architecture name for a Docker TARGETARCH."""
    for mapping in ARCHITECTURE_MAPPINGS.values():
        if mapping["container"] == container_arch:
            return mapping["cpu"]
    return container_arch


def container_arch_path(path_or_arch):
    """Replace CPU architecture names with container architecture names in a string.

    If input is a pure architecture name (e.g. "x86_64"), return the container name.
    If input contains architecture names (e.g. "uv-x86_64-aarch64.tar.gz"), replace them.
    """
    result = path_or_arch
    for mapping in ARCHITECTURE_MAPPINGS.values():
        result = result.replace(mapping["cpu"], mapping["container"])
    return result


def existing_container_arch_path(cpu_arch):
    """Return container arch path if mapping exists, else None."""
    for mapping in ARCHITECTURE_MAPPINGS.values():
        if mapping["cpu"] == cpu_arch:
            return mapping["container"]
    return None


def supported_cpu_arches():
    """Return all supported CPU architecture names."""
    return [mapping["cpu"] for mapping in ARCHITECTURE_MAPPINGS.values()]


def artifact_version(artifact):
    """Return resolved version string for one artifact."""
    return resolve_env_var(artifact.get("version", ""))


def artifact_cache_dir(name, artifact, cpu_arch, device="a2"):
    """Return cache directory for one artifact."""
    version = artifact_version(artifact)
    cache_reuse = artifact.get("cache_reuse", "arch_bound")

    if cache_reuse == "project_bound":
        return os.path.join(PROJECT_ROOT, "cache", name, version)
    elif cache_reuse == "device_bound":
        return os.path.join(PROJECT_ROOT, "cache", name, version, cpu_to_container_arch(cpu_arch), device)
    else:
        return os.path.join(PROJECT_ROOT, "cache", name, version, cpu_to_container_arch(cpu_arch))


def artifact_cache_content(name, artifact, cpu_arch, device="a2"):
    """Return expected cache content pattern for one artifact."""
    cache_dir = artifact_cache_dir(name, artifact, cpu_arch, device)
    output_files = artifact.get("output_files", [])

    if output_files:
        ctx = template_context(cpu_arch, artifact, device, DEVICES)
        return [os.path.join(cache_dir, format_template(pattern, ctx)) for pattern in output_files]

    return [os.path.join(cache_dir, "*")]


def artifact_cache_exists(name, artifact, cpu_arch, device="a2"):
    """Return whether cache content exists for one artifact."""
    import glob as glob_module

    patterns = artifact_cache_content(name, artifact, cpu_arch, device)
    if not patterns:
        return None

    for pattern in patterns:
        if not glob_module.glob(pattern):
            return False
    return True


def artifact_cache_size(name, artifact, cpu_arch, device="a2"):
    """Return total file size in bytes for cached artifacts, or None if not cached."""
    import glob as glob_module

    patterns = artifact_cache_content(name, artifact, cpu_arch, device)
    if not patterns:
        return None

    total_size = 0
    for pattern in patterns:
        matched_files = glob_module.glob(pattern)
        if not matched_files:
            return None
        for file_path in matched_files:
            if os.path.isfile(file_path):
                total_size += os.path.getsize(file_path)
    return total_size


def artifact_cache_version(artifact):
    """Return resolved version string for one artifact."""
    return artifact_version(artifact)


def device_context(device, devices):
    """Return device metadata excluding 'enabled' flag."""
    if device not in devices:
        return {}
    return {
        key: value
        for key, value in devices[device].items()
        if key != "enabled"
    }


def template_context(cpu_arch, artifact=None, device="a2", devices=None):
    """Return template variables for artifact metadata."""
    container_arch = cpu_to_container_arch(cpu_arch)
    context = {
        "cpu_arch": cpu_arch,
        "container_arch": container_arch,
        "device": device,
    }
    for key, value in device_context(device, devices or DEVICES).items():
        context[f"device_{key}"] = value
    if artifact:
        context.update({
            key: resolve_env_var(value).rstrip("/") if isinstance(value, str) else value
            for key, value in artifact.items()
            if key not in {"source", "build"}
        })
        context["version"] = artifact_version(artifact)
    return context


def format_template(template, context, **extra):
    """Format a template string with context variables."""
    values = dict(context)
    values.update(extra)
    return template.format_map(values)


def pip_wheel_glob(name, artifact):
    """Return expected wheel glob for one pip_wheel artifact."""
    del name
    return artifact["output_files"][0]


def source_artifact_required_wheel_patterns(artifact_name, artifact, cpu_arch, device):
    """Return expected wheel patterns for one source artifact."""
    cache_dir = artifact_cache_dir(artifact_name, artifact, cpu_arch, device)
    ctx = template_context(cpu_arch, artifact, device, DEVICES)
    return [
        os.path.join(cache_dir, format_template(pattern, ctx))
        for pattern in artifact["output_files"]
    ]
