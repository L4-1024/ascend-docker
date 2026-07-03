#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Artifact metadata loading, templates, and version resolution."""
import os
import re
import json

from build_system.artifacts.env import resolve_env_var, resolve_metadata_env
from build_system.artifacts.paths import (
    artifact_cache_dir,
    artifact_cache_exists,
    artifact_cache_version,
    container_arch_path,
    container_to_cpu_arch,
    supported_cpu_arches,
)

from build_system.config.loader import load_config_data as _load_config_data
from build_system.config.loader import deep_merge_json_objects as _deep_merge_json_objects
from build_system.config.loader import load_json_file as _load_json_file
from build_system.config.loader import load_json_object_with_includes as _load_json_object_with_includes

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))
SOFTWARE_PATH = os.path.abspath(os.environ.get("ASCEND_ARTIFACT_CACHE_DIR", os.path.join(PROJECT_ROOT, "cache")))

CACHE_REUSE_MODES = {"project_bound", "arch_bound", "device_bound"}
DOWNLOAD_ARTIFACT_METHODS = {"pip_wheel", "url"}

def artifact_layer_dir(layer, project_root=PROJECT_ROOT):
    """Return artifact metadata directory for one Docker layer."""
    return os.path.join(project_root, "config", "artifacts", f"{layer['index']}-{layer['name']}")


def load_layer_artifact_metadata(layer, project_root=PROJECT_ROOT):
    """Load one layer's download/build artifact metadata.
    
    Merges data from download/meta.json, build/meta.json, and software.json.
    software.json serves as the index file providing version/method/cache_reuse defaults.
    """
    layer_dir = artifact_layer_dir(layer, project_root)
    merged = {"download_artifacts": {}, "source_wheel_artifacts": {}}
    files = (("download/meta.json", "download_artifacts"), ("build/meta.json", "source_wheel_artifacts"))
    for filename, group_name in files:
        file_path = os.path.join(layer_dir, filename)
        if not os.path.exists(file_path):
            continue
        layer_artifacts = _load_json_file(file_path)
        if not isinstance(layer_artifacts, dict):
            raise ValueError(f"{file_path} 必须是字典格式")
        if "download_artifacts" in layer_artifacts or "source_wheel_artifacts" in layer_artifacts:
            raise ValueError(f"{file_path} 不应嵌套 download_artifacts/source_wheel_artifacts")
        merged[group_name] = _deep_merge_json_objects(merged[group_name], layer_artifacts)
    
    # Merge software.json as the index file for version/method/cache_reuse/output_files
    software_index = load_layer_software_index(layer, project_root)
    for artifact_name, software_config in software_index.items():
        method = software_config.get("method", "build")
        group_name = "download_artifacts" if method == "download" else "source_wheel_artifacts"
        
        if artifact_name not in merged[group_name]:
            # Artifact only in software.json, create minimal entry
            merged[group_name][artifact_name] = dict(software_config)
        else:
            # Merge software.json fields into existing entry (software.json provides defaults)
            existing = merged[group_name][artifact_name]
            for key in ["version", "method", "cache_reuse", "description", "output_files"]:
                if key in software_config and key not in existing:
                    existing[key] = software_config[key]
    
    return merged


def load_layer_software_index(layer, project_root=PROJECT_ROOT):
    """Load one layer's software.json index file."""
    layer_dir = artifact_layer_dir(layer, project_root)
    software_path = os.path.join(layer_dir, "software.json")
    if not os.path.exists(software_path):
        return {}
    data = _load_json_file(software_path)
    if not isinstance(data, dict):
        raise ValueError(f"{software_path} 必须是字典格式")
    # Filter out comment fields
    return {k: v for k, v in data.items() if not k.startswith('_')}


def discover_artifacts_from_software(layers, project_root=PROJECT_ROOT):
    """Discover all artifacts using merged metadata (download/meta.json + build/meta.json + software.json).
    
    Uses load_layer_artifact_metadata to get the merged view, which correctly
    classifies pip_wheel and url methods as downloads, and source builds as builds.
    
    Returns:
        dict with 'download' and 'build' lists, each containing (layer_index, artifact_name, artifact_config) tuples
    """
    download_artifacts = []
    build_artifacts = []
    
    for layer in layers:
        layer_index = int(layer['index'])
        metadata = load_layer_artifact_metadata(layer, project_root)
        
        for artifact_name, artifact_config in metadata.get('download_artifacts', {}).items():
            download_artifacts.append((layer_index, artifact_name, artifact_config))
        
        for artifact_name, artifact_config in metadata.get('source_wheel_artifacts', {}).items():
            build_artifacts.append((layer_index, artifact_name, artifact_config))
    
    return {
        'download': download_artifacts,
        'build': build_artifacts
    }


def prepare_steps_for_layer(layer):
    """Return all artifact names declared by one layer's metadata files."""
    metadata = load_layer_artifact_metadata(layer)
    return (
        list(metadata.get("download_artifacts", {}).keys())
        + list(metadata.get("source_wheel_artifacts", {}).keys())
    )


def artifact_version_env_name(version: str) -> str:
    """Return the leading environment variable name from a version expression."""
    match = re.match(r"\$\{([^:}]+)(?::-[^}]*)?\}$", version or "")
    if match:
        return match.group(1)
    return ""


def layer_artifact_build_args(layer):
    """Return Docker build args derived from one layer's artifact versions."""
    metadata = load_layer_artifact_metadata(layer)
    args = {}
    for group_name in ("download_artifacts", "source_wheel_artifacts"):
        for artifact in metadata.get(group_name, {}).values():
            version = artifact.get("version", "")
            env_name = artifact_version_env_name(version)
            if env_name:
                args.setdefault(env_name, version)
    return args


def layer_artifact_report_rows(layer):
    """Return per-layer artifact metadata rows for human-readable reports."""
    metadata = load_layer_artifact_metadata(layer)
    rows = []
    groups = (("download_artifacts", "download"), ("source_wheel_artifacts", "source_wheel"))
    for group_name, kind in groups:
        for name, artifact in metadata.get(group_name, {}).items():
            source = "-"
            if artifact.get("method") == "pip_wheel":
                source = f"{pip_wheel_package_name(name, artifact)}=={resolve_metadata_env(artifact.get('version', ''))}"
            elif artifact.get("repo", {}).get("url"):
                source = artifact["repo"]["url"]
            elif artifact.get("source", {}).get("url_template"):
                source = artifact["source"]["url_template"]
            rows.append({
                "artifact": name, "kind": kind,
                "method": artifact.get("method", kind),
                "cache_reuse": artifact.get("cache_reuse", "arch_bound"),
                "version": resolve_metadata_env(artifact.get("version", "")) or "-",
                "source": source,
            })
    return rows


def load_tool_artifacts(project_root=PROJECT_ROOT):
    """Load merged artifact metadata from global config and all layers."""
    artifacts_dir = os.path.join(project_root, "config", "artifacts")
    global_path = os.path.join(artifacts_dir, "global-config.json")
    merged = _load_json_file(global_path) if os.path.exists(global_path) else {}
    if not isinstance(merged, dict):
        raise ValueError("config/artifacts/global-config.json 必须是字典格式")
    for layer in _load_config_data(project_root):
        merged = _deep_merge_json_objects(merged, load_layer_artifact_metadata(layer, project_root))
    return merged


def artifact_metadata(name):
    """Return normalized metadata for a prepare artifact name."""
    if name in DOWNLOAD_ARTIFACTS:
        return DOWNLOAD_ARTIFACTS[name]
    if name in SOURCE_WHEEL_ARTIFACTS:
        return SOURCE_WHEEL_ARTIFACTS[name]
    raise ValueError(f"不支持的准备步骤: {name}")


def pip_wheel_package_name(artifact_name: str, artifact: dict) -> str:
    """Return the PyPI package name for one pip_wheel artifact."""
    del artifact
    return artifact_name


def pip_wheel_package_spec(name: str, artifact: dict, context: dict) -> str:
    """Return the pip requirement string for one pip_wheel artifact."""
    return f"{pip_wheel_package_name(name, artifact)}=={context['version']}"


def source_artifact_source_ref(artifact, version):
    """Return git ref for one source artifact."""
    source = artifact.get("source", {})
    if source.get("ref_env"):
        return resolve_env_var(os.environ.get(source["ref_env"], version))
    if source.get("ref"):
        return source["ref"].format(version=version)
    return ""


def source_artifact_build_arg_value(name, device, layers):
    """Resolve a build arg value from environment, artifacts, or layer config."""
    if name == "DEVICE":
        return resolve_env_var(os.environ.get(name, device))
    env_value = resolve_env_var(os.environ.get(name, ""))
    if env_value:
        return env_value
    for artifacts in (DOWNLOAD_ARTIFACTS, SOURCE_WHEEL_ARTIFACTS):
        for artifact in artifacts.values():
            version = artifact.get("version", "")
            if f"${{{name}:-" in version or f"${{{name}}}" in version:
                resolved = resolve_metadata_env(version)
                if resolved:
                    return resolved
    for layer in layers:
        value = layer.get("arg", {}).get(name)
        if value:
            resolved = resolve_metadata_env(value)
            if resolved:
                return resolved
    return ""


def _load_static_coordinates():
    """Load image coordinate metadata from global config."""
    global_config_path = os.path.join(PROJECT_ROOT, "config", "artifacts", "global-config.json")
    if not os.path.exists(global_config_path):
        return {}
    data = _load_json_file(global_config_path)
    return data.get("image_coordinates", {})


STATIC_IMAGE_COORDINATES = _load_static_coordinates()
DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE = "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:${SOURCE_ARTIFACT_BUILD_BASE_VERSION:-v3.7}"
DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE = "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:${SOURCE_ARTIFACT_BUILD_BASE_VERSION:-v3.7}"
DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE = "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:${SOURCE_ARTIFACT_BUILD_BASE_VERSION:-v3.7}"
DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE = "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:${SOURCE_ARTIFACT_BUILD_BASE_VERSION:-v3.7}"


def artifact_image_coordinates():
    """Return software coordinate metadata used by build args and reports."""
    return {name: dict(info) for name, info in STATIC_IMAGE_COORDINATES.items()}


def _load_artifact_groups():
    """Load download and source wheel artifact dicts from merged metadata."""
    merged = load_tool_artifacts()
    # Extract the nested artifact dicts
    download = merged.get("download_artifacts", {})
    source = merged.get("source_wheel_artifacts", {})
    return download, source


DOWNLOAD_ARTIFACTS, SOURCE_WHEEL_ARTIFACTS = _load_artifact_groups()


def supported_prepare_steps():
    """Return all known prepare step names."""
    return set(DOWNLOAD_ARTIFACTS) | set(SOURCE_WHEEL_ARTIFACTS)


def is_source_artifact_prepare_step(step):
    """Return whether a prepare step builds a cached source wheel artifact."""
    return step in SOURCE_WHEEL_ARTIFACTS


def is_direct_download_prepare_step(step):
    """Return whether a prepare step downloads or normalizes a binary artifact directly."""
    return step in DOWNLOAD_ARTIFACTS


def source_artifact_cache_reuse(step):
    """Return source artifact cache-reuse mode."""
    return SOURCE_WHEEL_ARTIFACTS.get(step, {}).get("cache_reuse", "arch_bound")


def list_prepare_artifacts(index, target_arch=None, device="a2"):
    """Return cache-plan rows for all prepare artifacts declared by one layer."""
    from build_system.config.loader import load_config_data
    from build_system.artifacts.paths import (
    artifact_cache_version,
        container_arch_path,
        container_to_cpu_arch,
        supported_cpu_arches,
        artifact_cache_dir,
        artifact_cache_content,
        artifact_cache_exists,
    )
    
    layer = None
    for cfg in load_config_data(PROJECT_ROOT):
        if int(cfg["index"]) == int(index):
            layer = cfg
            break
    if layer is None:
        raise KeyError(f"未找到索引为 {index} 的构建配置")
    
    if target_arch is None:
        cpu_archs = supported_cpu_arches()
    else:
        cpu_archs = [container_to_cpu_arch(target_arch)]
    
    rows = []
    for step in prepare_steps_for_layer(layer):
        art = artifact_metadata(step)
        row_cpu_archs = [cpu_archs[0]] if art.get("cache_reuse") == "project_bound" else cpu_archs
        for cpu_arch in row_cpu_archs:
            row_device = device if art.get("cache_reuse") == "device_bound" else "a2"
            # Determine kind from method or which group it's in
            method = art.get("method", "")
            kind = method if method else ("download" if step in DOWNLOAD_ARTIFACTS else "build")
            
            rows.append({
                "layer": int(layer["index"]),
                "layer_name": layer.get("name", ""),
                "artifact": step,
                "kind": kind,
                "method": method or kind,
                "cache_reuse": art.get("cache_reuse", "arch_bound"),
                "version": artifact_cache_version(art),
                "cpu_arch": cpu_arch,
                "container_arch": container_arch_path(cpu_arch),
                "device": row_device,
                "cache_dir": artifact_cache_dir(step, art, cpu_arch, row_device),
                "cache_content": artifact_cache_content(step, art, cpu_arch, row_device),
                "cached": artifact_cache_exists(step, art, cpu_arch, row_device),
            })
    return rows
