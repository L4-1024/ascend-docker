#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Artifact cache metadata, path, and validation helpers."""
import os
import re
import json

from build_system.config.loader import load_config_data as _load_config_data
from build_system.config.loader import deep_merge_json_objects as _deep_merge_json_objects
from build_system.config.loader import load_json_file as _load_json_file
from build_system.config.loader import load_json_object_with_includes as _load_json_object_with_includes


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))
SOFTWARE_PATH = os.path.abspath(os.environ.get("ASCEND_ARTIFACT_CACHE_DIR", os.path.join(PROJECT_ROOT, "tmp")))

CACHE_REUSE_MODES = {"project_bound", "arch_bound", "device_bound"}
DOWNLOAD_ARTIFACT_METHODS = {
    "pip_wheel",
    "url",
}


def artifact_layer_dir(layer, project_root=PROJECT_ROOT):
    """Return artifact metadata directory for one Docker layer."""
    return os.path.join(
        project_root,
        "config",
        "artifacts",
        f"{layer['index']}-{layer['name']}",
    )


def load_layer_artifact_metadata(layer, project_root=PROJECT_ROOT):
    """Load one layer's download/build artifact metadata."""
    layer_dir = artifact_layer_dir(layer, project_root)
    merged = {
        "download_artifacts": {},
        "source_wheel_artifacts": {},
    }
    files = (
        ("download.json", "download_artifacts"),
        ("build.json", "source_wheel_artifacts"),
    )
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
    return merged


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
    groups = (
        ("download_artifacts", "download"),
        ("source_wheel_artifacts", "source_wheel"),
    )
    for group_name, kind in groups:
        for name, artifact in metadata.get(group_name, {}).items():
            source = "-"
            if artifact.get("method") == "pip_wheel":
                source = f"{pip_wheel_package_name(name, artifact)}=={resolve_metadata_env(artifact.get('version', ''))}"
            elif artifact.get("repo", {}).get("url"):
                source = artifact["repo"]["url"]
            elif artifact.get("source", {}).get("url_template"):
                source = artifact["source"]["url_template"]
            rows.append(
                {
                    "artifact": name,
                    "kind": kind,
                    "method": artifact.get("method", kind),
                    "cache_reuse": artifact.get("cache_reuse", "arch_bound"),
                    "version": resolve_metadata_env(artifact.get("version", "")) or "-",
                    "source": source,
                }
            )
    return rows


def load_tool_artifacts(project_root=PROJECT_ROOT):
    artifacts_dir = os.path.join(project_root, "config", "artifacts")
    global_path = os.path.join(artifacts_dir, "global-config.json")
    merged = _load_json_file(global_path) if os.path.exists(global_path) else {}
    if not isinstance(merged, dict):
        raise ValueError("config/artifacts/global-config.json 必须是字典格式")

    for layer in _load_config_data(project_root):
        merged = _deep_merge_json_objects(
            merged,
            load_layer_artifact_metadata(layer, project_root),
        )

    return normalize_tool_artifacts(merged)


def normalize_tool_artifacts(tool_artifacts):
    """Normalize declarative artifact metadata into the internal execution shape."""
    validate_tool_artifacts(tool_artifacts)
    normalized = dict(tool_artifacts)
    normalized["download_artifacts"] = {
        name: normalize_download_artifact(artifact)
        for name, artifact in tool_artifacts.get("download_artifacts", {}).items()
    }
    normalized["source_wheel_artifacts"] = {
        name: normalize_source_wheel_artifact(artifact)
        for name, artifact in tool_artifacts.get("source_wheel_artifacts", {}).items()
    }
    return normalized


def validate_tool_artifacts(tool_artifacts):
    """Validate enum-like artifact metadata before mapping it to execution fields."""
    for name, artifact in tool_artifacts.get("download_artifacts", {}).items():
        validate_download_artifact(name, artifact)
    for name, artifact in tool_artifacts.get("source_wheel_artifacts", {}).items():
        validate_source_wheel_artifact(name, artifact)


def validate_download_artifact(name, artifact):
    method = artifact.get("method")
    cache_reuse = artifact.get("cache_reuse")

    if method not in DOWNLOAD_ARTIFACT_METHODS:
        raise ValueError(f"download_artifacts.{name} method 不受支持: {method}")
    if cache_reuse not in CACHE_REUSE_MODES:
        raise ValueError(f"download_artifacts.{name} cache_reuse 不受支持: {cache_reuse}")
    if method == "url" and not artifact.get("download_script"):
        raise ValueError(f"download_artifacts.{name} 缺少 download_script")
    if method == "pip_wheel":
        if not artifact.get("required_globs"):
            raise ValueError(f"download_artifacts.{name} 缺少 required_globs")
        for key in ("python_version", "implementation", "abi", "platform_template"):
            if not artifact.get("build", {}).get(key):
                raise ValueError(f"download_artifacts.{name} 缺少 build.{key}")


def validate_source_wheel_artifact(name, artifact):
    cache_reuse = artifact.get("cache_reuse")
    host_context_artifacts = artifact.get("host_context_artifacts", [])

    if cache_reuse not in CACHE_REUSE_MODES:
        raise ValueError(f"source_wheel_artifacts.{name} cache_reuse 不受支持: {cache_reuse}")
    if not artifact.get("repo", {}).get("url"):
        raise ValueError(f"source_wheel_artifacts.{name} 缺少 repo.url")
    if not artifact.get("build_script"):
        raise ValueError(f"source_wheel_artifacts.{name} 缺少 build_script")
    if not artifact.get("required_globs"):
        raise ValueError(f"source_wheel_artifacts.{name} 缺少 required_globs")
    if not isinstance(host_context_artifacts, list) or not all(isinstance(item, str) for item in host_context_artifacts):
        raise ValueError(f"source_wheel_artifacts.{name} host_context_artifacts 必须是字符串列表")


def resolve_metadata_env(value: str) -> str:
    if not isinstance(value, str):
        return value

    result = []
    index = 0
    while index < len(value):
        if not value.startswith("${", index):
            result.append(value[index])
            index += 1
            continue

        cursor = index + 2
        depth = 0
        while cursor < len(value):
            char = value[cursor]
            if char == "{":
                depth += 1
            elif char == "}":
                if depth == 0:
                    break
                depth -= 1
            cursor += 1
        if cursor >= len(value):
            result.append(value[index:])
            break

        expression = value[index + 2:cursor]
        var_name, separator, default_value = expression.partition(":-")
        result.append(os.environ.get(var_name, default_value if separator else ""))
        index = cursor + 1

    return "".join(result)


def normalize_download_artifact(artifact):
    normalized = dict(artifact)
    source = artifact.get("source", {})
    build = artifact.get("build", {})

    normalized.setdefault("strategy", "download")
    normalized.setdefault("type", artifact["method"])
    if "download_script" in artifact:
        normalized.setdefault("download_script", artifact["download_script"])
    if "url" in source:
        normalized.setdefault("download_url", source["url"])
    if "url_template" in source:
        normalized.setdefault("download_url_template", source["url_template"])
    if "base_url" in source:
        download_base_url = resolve_metadata_env(source["base_url"]).rstrip("/")
        download_base_url = download_base_url.replace("{version}", resolve_metadata_env(artifact.get("version", "")))
        normalized.setdefault("download_base_url", download_base_url)
    for key in (
        "python_version",
        "implementation",
        "abi",
        "platform_template",
        "index_url",
        "extra_index_urls",
    ):
        if key in build:
            normalized.setdefault(key, build[key])
    return normalized


def download_base_url(artifact):
    source = artifact.get("source", {})
    if "base_url" not in source:
        return artifact.get("download_base_url", "")
    download_base_url = resolve_metadata_env(source["base_url"]).rstrip("/")
    return download_base_url.replace("{version}", artifact_version(artifact))


def normalize_source_wheel_artifact(artifact):
    normalized = dict(artifact)
    repo = artifact.get("repo", {})

    normalized.setdefault("strategy", "source_wheel")
    normalized.setdefault("type", "source_wheel")
    normalized.setdefault("source", repo)
    normalized.setdefault("build_script", artifact["build_script"])
    return normalized


def load_architecture_manifest(project_root=PROJECT_ROOT):
    architecture_path = os.path.join(project_root, "config", "manifests", "architecture.json")
    return _load_json_object_with_includes(architecture_path)


def load_devices(project_root=PROJECT_ROOT):
    devices_path = os.path.join(project_root, "config", "manifests", "devices.json")
    with open(devices_path, "r", encoding="utf-8") as f:
        return json.load(f)


TOOL_ARTIFACTS = load_tool_artifacts()
ARCHITECTURE_MANIFEST = load_architecture_manifest()
ARCH_MAPPINGS = ARCHITECTURE_MANIFEST["architecture_mappings"]
CPU_TO_CONTAINER_ARCH = {item["cpu"]: item["container"] for item in ARCH_MAPPINGS.values()}
CONTAINER_TO_CPU_ARCH = {item["container"]: item["cpu"] for item in ARCH_MAPPINGS.values()}
DOWNLOAD_ARTIFACTS = TOOL_ARTIFACTS["download_artifacts"]
SOURCE_WHEEL_ARTIFACTS = TOOL_ARTIFACTS["source_wheel_artifacts"]
DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE = TOOL_ARTIFACTS["source_artifact_build_base"]
SOURCE_ARTIFACT_BUILD_ARGS = TOOL_ARTIFACTS.get("source_artifact_build_args", [])
STATIC_IMAGE_COORDINATES = TOOL_ARTIFACTS.get("image_coordinates", {})
DEVICES = load_devices()


def supported_cpu_arches():
    return list(CPU_TO_CONTAINER_ARCH.keys())


def cpu_to_container_arch(cpu_arch: str) -> str:
    return CPU_TO_CONTAINER_ARCH.get(cpu_arch, cpu_arch)


def container_to_cpu_arch(container_arch: str) -> str:
    return CONTAINER_TO_CPU_ARCH.get(container_arch, container_arch)


def rewrite_cpu_arch_tokens(value: str) -> str:
    for cpu_arch, container_arch in CPU_TO_CONTAINER_ARCH.items():
        value = value.replace(cpu_arch, container_arch)
    return value


def resolve_env_var(value: str) -> str:
    """解析环境变量，支持 ${VAR:-default} 和 $VAR 格式"""
    if not value:
        return value
    pattern = r'\$\{([^:}]+)(?::-([^}]*))?\}'

    def replace_var(match):
        var_name = match.group(1)
        default_value = match.group(2) if match.group(2) else ''
        return os.environ.get(var_name, default_value)

    result = re.sub(pattern, replace_var, value)
    simple_pattern = r'\$(\w+)'
    return re.sub(simple_pattern, lambda m: os.environ.get(m.group(1), m.group(0)), result)


DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE = resolve_env_var(DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE)

for artifact in SOURCE_WHEEL_ARTIFACTS.values():
    artifact["source_artifact_build_base"] = resolve_env_var(
        artifact.get("source_artifact_build_base", DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE)
    )


def artifact_version(artifact: dict) -> str:
    return resolve_env_var(artifact.get("version", ""))


def artifact_cache_version(artifact: dict) -> str:
    return artifact_version(artifact) or "latest"


def container_arch_path(cpu_arch_file_path):
    """将 CPU 架构命名路径转换为容器架构命名路径。"""
    return rewrite_cpu_arch_tokens(cpu_arch_file_path)


def artifact_cache_dir(name: str, artifact: dict, cpu_arch: str, device: str = "a2") -> str:
    """Return the standardized host cache directory for an artifact."""
    base = os.path.join(
        SOFTWARE_PATH,
        name,
        artifact_cache_version(artifact),
    )
    if artifact.get("cache_reuse") != "project_bound":
        base = os.path.join(base, container_arch_path(cpu_arch))
    if artifact.get("cache_reuse") == "device_bound":
        base = os.path.join(base, device)
    return base


def artifact_required_patterns(name: str, artifact: dict, cpu_arch: str, device: str = "a2") -> list:
    """Return cache file patterns that prove an artifact exists when metadata can express it."""
    cache_dir = artifact_cache_dir(name, artifact, cpu_arch, device)
    if name in SOURCE_WHEEL_ARTIFACTS:
        return [
            os.path.join(cache_dir, pattern)
            for pattern in artifact["required_globs"]
        ]
    if artifact.get("required_globs"):
        context = template_context(cpu_arch, artifact, device)
        return [
            os.path.join(cache_dir, format_template(pattern, context))
            for pattern in artifact["required_globs"]
        ]
    if artifact.get("type") == "pip_wheel":
        return [os.path.join(cache_dir, pip_wheel_glob(name, artifact))]
    return []


def artifact_metadata(name: str) -> dict:
    """Return normalized metadata for a prepare artifact name."""
    if name in DOWNLOAD_ARTIFACTS:
        return DOWNLOAD_ARTIFACTS[name]
    if name in SOURCE_WHEEL_ARTIFACTS:
        return SOURCE_WHEEL_ARTIFACTS[name]
    raise ValueError(f"不支持的准备步骤: {name}")


def artifact_image_coordinates():
    """Return software coordinate metadata used by build args and reports."""
    return {
        name: dict(info)
        for name, info in STATIC_IMAGE_COORDINATES.items()
    }


def device_context(device, devices):
    if device not in devices:
        return {}
    return {
        key: value
        for key, value in devices[device].items()
        if key != "enabled"
    }


def template_context(cpu_arch, artifact=None, device="a2", devices=None):
    """Return template variables shared by direct-download artifact metadata."""
    container_arch = container_arch_path(cpu_arch)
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
            if key not in {
                "source",
                "build",
            }
        })
        context["version"] = artifact_version(artifact)
    return context


def format_template(template, context, **extra):
    values = dict(context)
    values.update(extra)
    return template.format_map(values)


def pip_wheel_package_name(artifact_name: str, artifact: dict) -> str:
    """Return the PyPI package name for one pip_wheel artifact."""
    del artifact
    return artifact_name


def pip_wheel_package_spec(name: str, artifact: dict, context: dict) -> str:
    """Return the pip requirement string for one pip_wheel artifact."""
    return f"{pip_wheel_package_name(name, artifact)}=={context['version']}"


def pip_wheel_glob(name: str, artifact: dict) -> str:
    """Return the expected wheel glob for one pip_wheel artifact."""
    del name
    return artifact["required_globs"][0]


def source_artifact_source_ref(artifact, version):
    source = artifact.get("source", {})
    if source.get("ref_env"):
        return resolve_env_var(os.environ.get(source["ref_env"], version))
    if source.get("ref"):
        return source["ref"].format(version=version)
    return ""


def source_artifact_required_wheel_patterns(artifact_name, artifact, cpu_arch, device):
    cache_dir = artifact_cache_dir(artifact_name, artifact, cpu_arch, device)
    return [
        os.path.join(cache_dir, pattern)
        for pattern in artifact["required_globs"]
    ]


def source_artifact_build_arg_value(name, device, layers):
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


def supported_prepare_steps():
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
