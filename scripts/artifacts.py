
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build-preparation artifact orchestration.

This module owns the host-side cache preparation used by Docker builds:
direct binary downloads and source-built wheel exports. Artifact names and
strategies come from config/artifacts/<layer>/download.json and build.json;
shared architecture mappings come from config/manifests/architecture.json.
Layer config only references artifact names through prepare steps.
"""
import os
import re
import subprocess
import sys
import logging
import shutil
import shlex
import stat
import glob
import json
import hashlib
import threading
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from config_loader import load_config_data as _load_config_data
from config_loader import deep_merge_json_objects as _deep_merge_json_objects
from config_loader import load_json_file as _load_json_file
from config_loader import load_json_object_with_includes as _load_json_object_with_includes

__all__ = [
    "CACHE_REUSE_MODES",
    "DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE",
    "DOWNLOAD_ARTIFACT_METHODS",
    "DOWNLOAD_ARTIFACTS",
    "SOURCE_WHEEL_ARTIFACTS",
    "artifact_image_coordinates",
    "container_arch_path",
    "container_to_cpu_arch",
    "cpu_to_container_arch",
    "existing_container_arch_path",
    "is_direct_download_prepare_step",
    "is_source_artifact_prepare_step",
    "layer_artifact_report_rows",
    "list_prepare_artifacts",
    "layer_artifact_build_args",
    "prepare_steps_for_layer",
    "prepare_build_dependencies",
    "build_source_wheel_artifacts",
    "resolve_env_var",
    "source_artifact_cache_reuse",
    "supported_cpu_arches",
    "supported_prepare_steps",
]

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SCRIPT_DIR)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
_logger = logging.getLogger(__name__)

_SOFTWARE_PATH = os.path.abspath(os.environ.get("ASCEND_ARTIFACT_CACHE_DIR", os.path.join(_PROJECT_ROOT, "tmp")))
_CACHE_REUSE_MODES = {"project_bound", "arch_bound", "device_bound"}
_DOWNLOAD_ARTIFACT_METHODS = {
    "pip_wheel",
    "url",
}

def prepare_build_dependencies(
    index,
    target_arch,
    device="a2",
    steps=None,
):
    """Prepare host-side software artifacts required before building one Docker layer.

    Args:
        index: Docker layer index used only for progress/error logs, for example
            ``4`` for ``4-ascend-torch.dockerfile``.
        target_arch: Docker target architecture, either ``amd64`` or ``arm64``.
            When ``None``, prepare artifacts for all supported CPU architectures.
            A CPU architecture value such as ``x86_64`` is also accepted for
            source-artifact prebuild paths that already operate on CPU architecture names.
        device: Device key used when an artifact has device-bound metadata or
            output paths, for example ``a2``, ``a3``, or ``a5``.
        steps: Optional already-deduplicated artifact names to prepare for this
            layer. When omitted, all artifacts declared by the layer metadata are
            prepared.
    """
    if target_arch is None:
        cpu_archs = _supported_cpu_arches()
    else:
        cpu_archs = [_container_to_cpu_arch(target_arch)]

    if steps is None:
        prepare_steps = _prepare_steps_for_index(index)
    else:
        prepare_steps = list(steps)
        supported_steps = _supported_prepare_steps()
        unsupported_steps = [step for step in prepare_steps if step not in supported_steps]
        if unsupported_steps:
            raise ValueError(f"不支持的准备步骤: {unsupported_steps}")

    if not prepare_steps:
        _logger.info(f"do not need to download package, current index is {index}")
        return

    direct_steps = [step for step in prepare_steps if _is_direct_download_prepare_step(step)]
    source_steps = [step for step in prepare_steps if _is_source_artifact_prepare_step(step)]

    if target_arch is None:
        for step in direct_steps:
            _logger.info(
                "prepare step %s, current index is %s, cpu archs are %s, device is %s",
                step,
                index,
                ",".join(cpu_archs),
                device,
            )
            for cpu_arch in cpu_archs:
                _run_prepare_step(step, cpu_arch, device)
        if source_steps:
            _run_source_prepare_batch(index, source_steps, cpu_archs, device)
        return

    for cpu_arch in cpu_archs:
        for step in direct_steps:
            _logger.info(f"prepare step {step}, current index is {index}, cpu arch is {cpu_arch}")
            _run_prepare_step(step, cpu_arch, device)
        if source_steps:
            _logger.info(
                "prepare source steps %s, current index is %s, cpu arch is %s, device is %s",
                ",".join(source_steps),
                index,
                cpu_arch,
                device,
            )
            build_source_wheel_artifacts(source_steps, cpu_arch, device)


def _source_artifact_arch_workers(count):
    """Return bounded source build concurrency for multi-arch prepare calls."""
    raw_value = os.environ.get("SOURCE_ARTIFACT_ARCH_WORKERS")
    if raw_value:
        try:
            return max(1, min(count, int(raw_value)))
        except ValueError:
            _logger.warning("忽略非法 SOURCE_ARTIFACT_ARCH_WORKERS=%s", raw_value)
    return min(count, 2)


def _run_source_prepare_batch(index, source_steps, cpu_archs, device):
    """Build source prepare steps as one layer batch per architecture."""
    batch_plan = "; ".join(
        f"{cpu_arch}=[{','.join(source_steps)}]"
        for cpu_arch in cpu_archs
    )
    workers = _source_artifact_arch_workers(len(cpu_archs))
    _logger.info(
        "并发预构建源码缓存产物: target=%s device=%s workers=%s plan=%s",
        index,
        device,
        workers,
        batch_plan,
    )

    def run_source_build(cpu_arch):
        _logger.info(
            "预构建源码缓存产物: target=%s arch=%s device=%s steps=%s",
            index,
            cpu_arch,
            device,
            ",".join(source_steps),
        )
        build_source_wheel_artifacts(source_steps, cpu_arch, device)

    if len(cpu_archs) == 1:
        run_source_build(cpu_archs[0])
        return

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(run_source_build, cpu_arch) for cpu_arch in cpu_archs]
        for future in as_completed(futures):
            future.result()

def _prepare_steps_for_index(index):
    """Return artifact prepare steps declared by a Docker layer's metadata files."""
    layer = _layer_config_for_index(index)
    return _prepare_steps_for_layer(layer)


def _layer_config_for_index(index):
    """Return the build layer config for a Docker layer index."""
    index = str(index)
    for layer in _load_config_data(_PROJECT_ROOT):
        if str(layer.get("index")) == index:
            return layer
    raise ValueError(f"不支持的构建层 index: {index}")


def _artifact_layer_dir(layer, project_root=_PROJECT_ROOT):
    """Return artifact metadata directory for one Docker layer."""
    return os.path.join(
        project_root,
        "config",
        "artifacts",
        f"{layer['index']}-{layer['name']}",
    )


def _load_layer_artifact_metadata(layer, project_root=_PROJECT_ROOT):
    """Load one layer's download/build artifact metadata."""
    layer_dir = _artifact_layer_dir(layer, project_root)
    merged = {}
    for filename in ("download.json", "build.json"):
        file_path = os.path.join(layer_dir, filename)
        if not os.path.exists(file_path):
            continue
        layer_artifacts = _load_json_file(file_path)
        if not isinstance(layer_artifacts, dict):
            raise ValueError(f"{file_path} 必须是字典格式")
        merged = _deep_merge_json_objects(merged, layer_artifacts)
    return merged


def _prepare_steps_for_layer(layer):
    """Return all artifact names declared by one layer's metadata files."""
    metadata = _load_layer_artifact_metadata(layer)
    return (
        list(metadata.get("download_artifacts", {}).keys())
        + list(metadata.get("source_wheel_artifacts", {}).keys())
    )


def _artifact_version_env_name(version: str) -> str:
    """Return the leading environment variable name from a version expression."""
    match = re.match(r"\$\{([^:}]+)(?::-[^}]*)?\}$", version or "")
    if match:
        return match.group(1)
    return ""


def _layer_artifact_build_args(layer):
    """Return Docker build args derived from one layer's artifact versions."""
    metadata = _load_layer_artifact_metadata(layer)
    args = {}
    for group_name in ("download_artifacts", "source_wheel_artifacts"):
        for artifact in metadata.get(group_name, {}).values():
            version = artifact.get("version", "")
            env_name = _artifact_version_env_name(version)
            if env_name:
                args.setdefault(env_name, version)
    return args


def _layer_artifact_report_rows(layer):
    """Return per-layer artifact metadata rows for human-readable reports."""
    metadata = _load_layer_artifact_metadata(layer)
    rows = []
    groups = (
        ("download_artifacts", "download"),
        ("source_wheel_artifacts", "source_wheel"),
    )
    for group_name, kind in groups:
        for name, artifact in metadata.get(group_name, {}).items():
            source = "-"
            if artifact.get("package"):
                source = artifact["package"].format(version=_resolve_metadata_env(artifact.get("version", "")))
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
                    "version": _resolve_metadata_env(artifact.get("version", "")) or "-",
                    "source": source,
                }
            )
    return rows

def _load_tool_artifacts(project_root=_PROJECT_ROOT):
    artifacts_dir = os.path.join(project_root, "config", "artifacts")
    global_path = os.path.join(artifacts_dir, "global-config.json")
    merged = _load_json_file(global_path) if os.path.exists(global_path) else {}
    if not isinstance(merged, dict):
        raise ValueError("config/artifacts/global-config.json 必须是字典格式")

    for layer in _load_config_data(project_root):
        merged = _deep_merge_json_objects(
            merged,
            _load_layer_artifact_metadata(layer, project_root),
        )

    return _normalize_tool_artifacts(merged)


def _normalize_tool_artifacts(tool_artifacts):
    """Normalize declarative artifact metadata into the internal execution shape."""
    _validate_tool_artifacts(tool_artifacts)
    normalized = dict(tool_artifacts)
    normalized["download_artifacts"] = {
        name: _normalize_download_artifact(artifact)
        for name, artifact in tool_artifacts.get("download_artifacts", {}).items()
    }
    normalized["source_wheel_artifacts"] = {
        name: _normalize_source_wheel_artifact(artifact)
        for name, artifact in tool_artifacts.get("source_wheel_artifacts", {}).items()
    }
    return normalized


def _validate_tool_artifacts(tool_artifacts):
    """Validate enum-like artifact metadata before mapping it to execution fields."""
    for name, artifact in tool_artifacts.get("download_artifacts", {}).items():
        _validate_download_artifact(name, artifact)
    for name, artifact in tool_artifacts.get("source_wheel_artifacts", {}).items():
        _validate_source_wheel_artifact(name, artifact)


def _validate_download_artifact(name, artifact):
    method = artifact.get("method")
    cache_reuse = artifact.get("cache_reuse")

    if method not in _DOWNLOAD_ARTIFACT_METHODS:
        raise ValueError(f"download_artifacts.{name} method 不受支持: {method}")
    if cache_reuse not in _CACHE_REUSE_MODES:
        raise ValueError(f"download_artifacts.{name} cache_reuse 不受支持: {cache_reuse}")
    if method == "url" and not artifact.get("download_script"):
        raise ValueError(f"download_artifacts.{name} 缺少 download_script")
    if method == "pip_wheel":
        for key in ("package", "wheel_glob"):
            if not artifact.get(key):
                raise ValueError(f"download_artifacts.{name} 缺少 {key}")
        for key in ("python_version", "implementation", "abi", "platform_template"):
            if not artifact.get("build", {}).get(key):
                raise ValueError(f"download_artifacts.{name} 缺少 build.{key}")


def _validate_source_wheel_artifact(name, artifact):
    cache_reuse = artifact.get("cache_reuse")
    host_context_artifacts = artifact.get("host_context_artifacts", [])

    if cache_reuse not in _CACHE_REUSE_MODES:
        raise ValueError(f"source_wheel_artifacts.{name} cache_reuse 不受支持: {cache_reuse}")
    if not artifact.get("repo", {}).get("url"):
        raise ValueError(f"source_wheel_artifacts.{name} 缺少 repo.url")
    if not artifact.get("build_script"):
        raise ValueError(f"source_wheel_artifacts.{name} 缺少 build_script")
    if not artifact.get("wheel", {}).get("glob"):
        raise ValueError(f"source_wheel_artifacts.{name} 缺少 wheel.glob")
    if not isinstance(host_context_artifacts, list) or not all(isinstance(item, str) for item in host_context_artifacts):
        raise ValueError(f"source_wheel_artifacts.{name} host_context_artifacts 必须是字符串列表")



def _resolve_metadata_env(value: str) -> str:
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

def _normalize_download_artifact(artifact):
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
        download_base_url = _resolve_metadata_env(source["base_url"]).rstrip("/")
        download_base_url = download_base_url.replace("{version}", _resolve_metadata_env(artifact.get("version", "")))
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


def _download_base_url(artifact):
    source = artifact.get("source", {})
    if "base_url" not in source:
        return artifact.get("download_base_url", "")
    download_base_url = _resolve_metadata_env(source["base_url"]).rstrip("/")
    return download_base_url.replace("{version}", _artifact_version(artifact))


def _source_artifact_build_arg_value(name, device):
    if name == "DEVICE":
        return _resolve_env_var(os.environ.get(name, device))

    env_value = _resolve_env_var(os.environ.get(name, ""))
    if env_value:
        return env_value

    for artifacts in (_DOWNLOAD_ARTIFACTS, _SOURCE_WHEEL_ARTIFACTS):
        for artifact in artifacts.values():
            version = artifact.get("version", "")
            if f"${{{name}:-" in version or f"${{{name}}}" in version:
                resolved = _resolve_metadata_env(version)
                if resolved:
                    return resolved

    for layer in _load_config_data(_PROJECT_ROOT):
        value = layer.get("arg", {}).get(name)
        if value:
            resolved = _resolve_metadata_env(value)
            if resolved:
                return resolved

    return ""


def _normalize_source_wheel_artifact(artifact):
    normalized = dict(artifact)
    repo = artifact.get("repo", {})
    wheel = artifact.get("wheel", {})

    normalized.setdefault("strategy", "source_wheel")
    normalized.setdefault("type", "source_wheel")
    normalized.setdefault("source", repo)
    normalized.setdefault("wheel_glob", wheel["glob"])
    if "required_globs" in wheel:
        normalized.setdefault("required_wheel_globs", wheel["required_globs"])
    normalized.setdefault("build_script", artifact["build_script"])
    return normalized


def _load_architecture_manifest(project_root=_PROJECT_ROOT):
    architecture_path = os.path.join(project_root, "config", "manifests", "architecture.json")
    return _load_json_object_with_includes(architecture_path)


_TOOL_ARTIFACTS = _load_tool_artifacts()
_ARCHITECTURE_MANIFEST = _load_architecture_manifest()
_ARCH_MAPPINGS = _ARCHITECTURE_MANIFEST["architecture_mappings"]
_CPU_TO_CONTAINER_ARCH = {item["cpu"]: item["container"] for item in _ARCH_MAPPINGS.values()}
_CONTAINER_TO_CPU_ARCH = {item["container"]: item["cpu"] for item in _ARCH_MAPPINGS.values()}
_DOWNLOAD_ARTIFACTS = _TOOL_ARTIFACTS["download_artifacts"]
_SOURCE_WHEEL_ARTIFACTS = _TOOL_ARTIFACTS["source_wheel_artifacts"]
_DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE = _TOOL_ARTIFACTS["source_artifact_build_base"]
_SOURCE_ARTIFACT_BUILD_ARGS = _TOOL_ARTIFACTS.get("source_artifact_build_args", [])
_STATIC_IMAGE_COORDINATES = _TOOL_ARTIFACTS.get("image_coordinates", {})


def _load_devices(project_root=_PROJECT_ROOT):
    devices_path = os.path.join(project_root, "config", "manifests", "devices.json")
    with open(devices_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _enabled_devices(project_root=_PROJECT_ROOT):
    return [
        device
        for device, info in _load_devices(project_root).items()
        if info.get("enabled", True)
    ]


def _supported_cpu_arches():
    return list(_CPU_TO_CONTAINER_ARCH.keys())


def _cpu_to_container_arch(cpu_arch: str) -> str:
    return _CPU_TO_CONTAINER_ARCH.get(cpu_arch, cpu_arch)


def _container_to_cpu_arch(container_arch: str) -> str:
    return _CONTAINER_TO_CPU_ARCH.get(container_arch, container_arch)


def _rewrite_cpu_arch_tokens(value: str) -> str:
    for cpu_arch, container_arch in _CPU_TO_CONTAINER_ARCH.items():
        value = value.replace(cpu_arch, container_arch)
    return value


def _resolve_env_var(value: str) -> str:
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
    result = re.sub(simple_pattern, lambda m: os.environ.get(m.group(1), m.group(0)), result)
    return result


_DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE = _resolve_env_var(_DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE)

for artifact in _SOURCE_WHEEL_ARTIFACTS.values():
    artifact["source_artifact_build_base"] = _resolve_env_var(
        artifact.get("source_artifact_build_base", _DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE)
    )


def _artifact_version(artifact: dict) -> str:
    return _resolve_env_var(artifact.get("version", ""))


def _artifact_cache_version(artifact: dict) -> str:
    return _artifact_version(artifact) or "latest"


def _artifact_cache_dir(name: str, artifact: dict, cpu_arch: str, device: str = "a2") -> str:
    """Return the standardized host cache directory for an artifact."""
    base = os.path.join(
        _SOFTWARE_PATH,
        name,
        _artifact_cache_version(artifact),
    )
    if artifact.get("cache_reuse") != "project_bound":
        base = os.path.join(base, _container_arch_path(cpu_arch))
    if artifact.get("cache_reuse") == "device_bound":
        base = os.path.join(base, device)
    return base


def _artifact_required_patterns(name: str, artifact: dict, cpu_arch: str, device: str = "a2") -> list:
    """Return cache file patterns that prove an artifact exists when metadata can express it."""
    cache_dir = _artifact_cache_dir(name, artifact, cpu_arch, device)
    if name in _SOURCE_WHEEL_ARTIFACTS:
        return [
            os.path.join(cache_dir, pattern)
            for pattern in artifact.get("required_wheel_globs", [artifact["wheel_glob"]])
        ]
    if artifact.get("required_globs"):
        context = _template_context(cpu_arch, artifact, device)
        return [
            os.path.join(cache_dir, _format_template(pattern, context))
            for pattern in artifact["required_globs"]
        ]
    if artifact.get("type") == "pip_wheel":
        return [os.path.join(cache_dir, artifact.get("wheel_glob", "*.whl"))]
    return []


def _artifact_cache_exists(name: str, artifact: dict, cpu_arch: str, device: str = "a2") -> bool:
    """Return whether the standardized cache already contains a valid artifact."""
    patterns = _artifact_required_patterns(name, artifact, cpu_arch, device)
    if patterns:
        validator = _valid_wheel if name in _SOURCE_WHEEL_ARTIFACTS or artifact.get("type") == "pip_wheel" else _valid_cached_file
        return all(any(validator(path) for path in glob.glob(pattern)) for pattern in patterns)

    return None


def _artifact_metadata(name: str) -> dict:
    """Return normalized metadata for a prepare artifact name."""
    if name in _DOWNLOAD_ARTIFACTS:
        return _DOWNLOAD_ARTIFACTS[name]
    if name in _SOURCE_WHEEL_ARTIFACTS:
        return _SOURCE_WHEEL_ARTIFACTS[name]
    raise ValueError(f"不支持的准备步骤: {name}")


def _artifact_image_coordinates():
    """Return software coordinate metadata used by build args and reports."""
    return {
        name: dict(info)
        for name, info in _STATIC_IMAGE_COORDINATES.items()
    }

def _stream_process_output(process, prefix=None):
    """Stream process output line by line with an optional log prefix."""
    for line in process.stdout:
        line = line.rstrip()
        if not line:
            continue
        if prefix:
            _logger.info("[%s] %s", prefix, line)
        else:
            _logger.info(line)


def _run_command(cmd, check=True, stream=False, prefix=None, env=None):
    """Execute shell command with proper error handling."""
    if stream:
        _logger.info(f"执行命令: {cmd}")
        process = subprocess.Popen(
            cmd,
            shell=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        )
        _stream_process_output(process, prefix=prefix)
        returncode = process.wait()
        if check and returncode != 0:
            _logger.error(f"Command failed: {cmd}")
            raise subprocess.CalledProcessError(returncode, cmd)
        return subprocess.CompletedProcess(cmd, returncode)

    try:
        result = subprocess.run(
            cmd,
            shell=True,
            check=check,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        if result.stdout:
            _logger.info(result.stdout.strip())
        if result.stderr:
            _logger.debug(result.stderr.strip())
        return result
    except subprocess.CalledProcessError as e:
        _logger.error(f"Command failed: {cmd}")
        _logger.error(f"Error: {e.stderr}")
        raise

def _source_artifact_build_retries():
    """Return retry count for transient buildx/source-build failures."""
    raw_value = os.environ.get("SOURCE_ARTIFACT_BUILD_RETRIES", "1")
    try:
        return max(0, int(raw_value))
    except ValueError:
        _logger.warning("忽略非法 SOURCE_ARTIFACT_BUILD_RETRIES=%s", raw_value)
        return 1


def _bootstrap_buildx_builder(env=None):
    """Best-effort wake-up for the current buildx builder before a retry."""
    try:
        _run_command(
            "docker buildx inspect --bootstrap",
            check=False,
            stream=True,
            prefix="buildx-bootstrap",
            env=env,
        )
    except Exception as exc:  # pragma: no cover - diagnostic best effort only
        _logger.warning("buildx bootstrap failed before retry: %s", exc)


def _run_source_buildx_command(cmd, log_prefix, env):
    """Run a source buildx command with limited retries for transient builder loss."""
    attempts = _source_artifact_build_retries() + 1
    last_error = None
    for attempt in range(1, attempts + 1):
        if attempt > 1:
            _logger.info(
                "源码构建批次重试: attempt=%s/%s prefix=%s",
                attempt,
                attempts,
                log_prefix,
            )
            _bootstrap_buildx_builder(env=env)
        try:
            return _run_command(cmd, stream=True, prefix=log_prefix, env=env)
        except subprocess.CalledProcessError as exc:
            last_error = exc
            if attempt >= attempts:
                raise
            _logger.warning(
                "源码构建批次失败，准备重试: attempt=%s/%s prefix=%s returncode=%s",
                attempt,
                attempts,
                log_prefix,
                exc.returncode,
            )
    if last_error is not None:
        raise last_error


def _run_streaming_command(cmd, check=True, env=None):
    """Execute shell command without capturing output so download progress is visible."""
    _logger.info(f"执行命令: {cmd}")
    result = subprocess.run(cmd, shell=True, check=False, env=env)
    if check and result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, cmd)
    return result

def _download_file(download_url, cpu_arch_file_path):
    os.makedirs(os.path.dirname(cpu_arch_file_path), exist_ok=True)
    container_arch_file_path = _container_arch_path(cpu_arch_file_path)
    if os.path.exists(container_arch_file_path):
        _logger.info(f"文件 {container_arch_file_path} 已存在，跳过下载")
        return
    # 添加超时和重试机制
    wget_cmd = ["wget", "--no-check-certificate", "--progress=dot:giga", "--timeout=30", "--tries=3", "-O", container_arch_file_path, download_url]
    _run_streaming_command(" ".join(wget_cmd))

def _download_cpu_arch_file(download_url, cpu_arch_file_path):
    os.makedirs(os.path.dirname(cpu_arch_file_path), exist_ok=True)
    if os.path.exists(cpu_arch_file_path):
        _logger.info(f"文件 {cpu_arch_file_path} 已存在，跳过下载")
        return
    # 添加超时和重试机制
    wget_cmd = ["wget", "--no-check-certificate", "--progress=dot:giga", "--timeout=30", "--tries=3", "-O", cpu_arch_file_path, download_url]
    _run_streaming_command(" ".join(wget_cmd))

def _valid_wheel(path):
    """检查 wheel 是否完整可读，避免复用中断下载留下的空文件。"""
    return os.path.exists(path) and os.path.getsize(path) > 0 and shutil.which("unzip") and _run_command(
        f"unzip -t {path} >/dev/null",
        check=False,
    ).returncode == 0


def _valid_cached_file(path):
    """Return whether a non-wheel cached file exists and is non-empty."""
    return os.path.exists(path) and os.path.getsize(path) > 0


def _package_name_2_container_arch(cpu_arch_file_path):
    container_arch_file_path = _container_arch_path(cpu_arch_file_path)
    if os.path.exists(cpu_arch_file_path):
        if os.path.exists(container_arch_file_path):
            _logger.info(f"文件 {container_arch_file_path} 已存在，跳过移动")
            return
        cmd = f"mv -f {cpu_arch_file_path} {container_arch_file_path} || exit 1"
        _logger.info(f"执行命令: {cmd}")
        _run_command(cmd)

def _existing_container_arch_path(cpu_arch_file_path):
    """返回按下载规则实际落盘的路径。"""
    container_arch_file_path = _container_arch_path(cpu_arch_file_path)
    if os.path.exists(container_arch_file_path):
        return container_arch_file_path
    return cpu_arch_file_path

def _container_arch_path(cpu_arch_file_path):
    """将 CPU 架构命名路径转换为容器架构命名路径。"""
    return _rewrite_cpu_arch_tokens(cpu_arch_file_path)

def _remove_tree(path):
    """删除可能来自压缩包且权限异常的目录。"""
    def make_writable_and_retry(func, target_path, exc_info):
        del exc_info
        os.chmod(target_path, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
        func(target_path)

    if os.path.isdir(path):
        shutil.rmtree(path, onerror=make_writable_and_retry)

def _device_context(device, project_root=_PROJECT_ROOT):
    devices = _load_devices(project_root)
    if device not in devices:
        return {}
    return {
        key: value
        for key, value in devices[device].items()
        if key != "enabled"
    }


def _template_context(cpu_arch, artifact=None, device="a2"):
    """Return template variables shared by direct-download artifact metadata."""
    container_arch = _container_arch_path(cpu_arch)
    context = {
        "cpu_arch": cpu_arch,
        "container_arch": container_arch,
        "device": device,
    }
    for key, value in _device_context(device).items():
        context[f"device_{key}"] = value
    if artifact:
        context.update({
            key: _resolve_env_var(value).rstrip("/") if isinstance(value, str) else value
            for key, value in artifact.items()
            if key not in {
                "source",
                "build",
            }
        })
        context["version"] = _artifact_version(artifact)
    return context


def _format_template(template, context, **extra):
    values = dict(context)
    values.update(extra)
    return template.format_map(values)


def _download_pip_wheel_artifact(name, artifact, cpu_arch, device="a2"):
    context = _template_context(cpu_arch, artifact, device)
    normalized_dir = _artifact_cache_dir(name, artifact, cpu_arch, device)
    wheel_pattern = artifact.get("wheel_glob", "*.whl")
    normalized_wheels = glob.glob(os.path.join(normalized_dir, wheel_pattern))
    if normalized_wheels and all(_valid_wheel(path) for path in normalized_wheels):
        _logger.info(f"pip wheel 已存在且校验通过，跳过下载: {normalized_dir}")
        return

    _remove_tree(normalized_dir)
    os.makedirs(normalized_dir, exist_ok=True)

    cmd = [
        sys.executable,
        "-m",
        "pip",
        "download",
        "--no-deps",
        "--only-binary=:all:",
        "--platform",
        _format_template(artifact["platform_template"], context),
        "--python-version",
        context["python_version"],
        "--implementation",
        _pip_implementation_tag(artifact["implementation"]),
        "--abi",
        artifact["abi"],
        "--progress-bar",
        "raw",
    ]
    if artifact.get("index_url"):
        cmd.extend(["--index-url", _resolve_env_var(artifact["index_url"])])
    for extra_index_url in artifact.get("extra_index_urls", []):
        cmd.extend(["--extra-index-url", _resolve_env_var(extra_index_url)])
    cmd.extend([
        "-d",
        normalized_dir,
        _format_template(artifact["package"], context),
    ])
    log_prefix = f"download:{context['container_arch']}:{device}:{name}"
    _run_command(" ".join(shlex.quote(str(part)) for part in cmd), stream=True, prefix=log_prefix)
    downloaded_wheels = glob.glob(os.path.join(normalized_dir, wheel_pattern))
    if not downloaded_wheels or not all(_valid_wheel(path) for path in downloaded_wheels):
        raise RuntimeError(f"下载后的 {name} wheel 无效或不存在: {normalized_dir}/{wheel_pattern}")


def _pip_implementation_tag(implementation):
    """Return the pip --implementation tag for a human-readable runtime name."""
    tags = {
        "cpython": "cp",
        "pypy": "pp",
        "jython": "jy",
        "ironpython": "ip",
    }
    value = implementation.strip()
    return tags.get(value.lower(), value)


def _download_url_artifact(name, artifact, cpu_arch, device="a2"):
    """Run an artifact-specific direct-download script."""
    context = _template_context(cpu_arch, artifact, device)
    script = os.path.join(_PROJECT_ROOT, "config", "artifacts", artifact["download_script"])
    if not os.path.exists(script):
        raise RuntimeError(f"{name} download_script 不存在: {artifact['download_script']}")
    env = os.environ.copy()
    env.update({
        "ARTIFACT_NAME": name,
        "ARTIFACT_VERSION": _artifact_version(artifact),
        "ARTIFACT_CACHE_VERSION": _artifact_cache_version(artifact),
        "ARTIFACT_CACHE_DIR": _artifact_cache_dir(name, artifact, cpu_arch, device),
        "ARTIFACT_CACHE_REUSE": artifact["cache_reuse"],
        "ARTIFACT_SCOPE": artifact["cache_reuse"],
        "CPU_ARCH": context["cpu_arch"],
        "CONTAINER_ARCH": context["container_arch"],
        "DEVICE": device,
        "PROJECT_ROOT": _PROJECT_ROOT,
        "SOFTWARE_PATH": _SOFTWARE_PATH,
        "DOWNLOAD_URL": artifact.get("download_url", ""),
        "DOWNLOAD_URL_TEMPLATE": artifact.get("download_url_template", ""),
        "DOWNLOAD_BASE_URL": _download_base_url(artifact),
    })
    for key, value in context.items():
        env[f"ARTIFACT_CONTEXT_{key.upper()}"] = str(value)
    _run_streaming_command(" ".join(shlex.quote(part) for part in ["bash", script]), env=env)


def _run_direct_download_artifact(name, cpu_arch, device="a2"):
    artifact = _DOWNLOAD_ARTIFACTS[name]
    artifact_type = artifact.get("type")
    if artifact_type == "url":
        return _download_url_artifact(name, artifact, cpu_arch, device)
    if artifact_type == "pip_wheel":
        return _download_pip_wheel_artifact(name, artifact, cpu_arch, device)
    raise ValueError(f"不支持的直接下载产物类型: {name} type={artifact_type}")


def _source_artifact_source_ref(artifact, version):
    source = artifact.get("source", {})
    if source.get("ref_env"):
        return _resolve_env_var(os.environ.get(source["ref_env"], version))
    if source.get("ref"):
        return source["ref"].format(version=version)
    return ""


def _source_artifact_required_wheel_patterns(artifact_name, artifact, cpu_arch, device):
    cache_dir = _artifact_cache_dir(artifact_name, artifact, cpu_arch, device)
    return [
        os.path.join(cache_dir, pattern)
        for pattern in artifact.get("required_wheel_globs", [artifact["wheel_glob"]])
    ]


def _source_artifact_cache_valid(artifact_name, artifact, cpu_arch, device):
    required_wheel_patterns = _source_artifact_required_wheel_patterns(artifact_name, artifact, cpu_arch, device)
    return all(any(_valid_wheel(path) for path in glob.glob(pattern)) for pattern in required_wheel_patterns)


def _source_artifact_batch_output_dir(artifact_names, cpu_arch, device):
    if len(artifact_names) == 1:
        artifact = _SOURCE_WHEEL_ARTIFACTS[artifact_names[0]]
        return _artifact_cache_dir(artifact_names[0], artifact, cpu_arch, device)
    digest = hashlib.sha256("|".join(artifact_names).encode("utf-8")).hexdigest()[:12]
    container_arch = _container_arch_path(cpu_arch)
    return os.path.join(_SOFTWARE_PATH, ".source-build", container_arch, device, digest)


def _copy_built_source_artifact_outputs(output_root, artifact_names, cpu_arch, device):
    for artifact_name in artifact_names:
        artifact = _SOURCE_WHEEL_ARTIFACTS[artifact_name]
        cache_dir = _artifact_cache_dir(artifact_name, artifact, cpu_arch, device)
        built_dir = os.path.join(output_root, artifact_name)
        if not os.path.isdir(built_dir):
            continue
        os.makedirs(cache_dir, exist_ok=True)
        for wheel in glob.glob(os.path.join(built_dir, "*.whl")):
            shutil.copy2(wheel, os.path.join(cache_dir, os.path.basename(wheel)))


def _source_artifact_batch_failures(output_root, artifact_names):
    """Return source artifacts that reported failed or missing batch status."""
    failures = []
    status_root = os.path.join(output_root, ".source-status")
    if not os.path.isdir(status_root):
        return failures
    for artifact_name in artifact_names:
        status_path = os.path.join(status_root, f"{artifact_name}.json")
        if not os.path.exists(status_path):
            failures.append(f"{artifact_name}: missing status")
            continue
        try:
            with open(status_path, "r", encoding="utf-8") as f:
                status = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            failures.append(f"{artifact_name}: invalid status ({exc})")
            continue
        if status.get("status") != "ok":
            phase = status.get("phase", "unknown")
            message = status.get("message", "")
            detail = f"{artifact_name}: failed during {phase}"
            if message:
                detail = f"{detail}: {message}"
            failures.append(detail)
    return failures


def _source_artifact_host_context_dir(artifact_names, cpu_arch, device="a2"):
    """Create the smallest host-cache context required by source build scripts."""
    container_arch = _container_arch_path(cpu_arch)
    context_root = os.path.join(_SOFTWARE_PATH, ".source-context", container_arch)
    shutil.rmtree(context_root, ignore_errors=True)
    os.makedirs(context_root, exist_ok=True)

    host_artifacts = []
    for artifact_name in artifact_names:
        artifact = _SOURCE_WHEEL_ARTIFACTS[artifact_name]
        for host_artifact in artifact.get("host_context_artifacts", []):
            if host_artifact not in host_artifacts:
                host_artifacts.append(host_artifact)

    for host_artifact in host_artifacts:
        artifact = _artifact_metadata(host_artifact)
        source_dir = _artifact_cache_dir(host_artifact, artifact, cpu_arch, device)
        relative_dir = os.path.relpath(source_dir, _SOFTWARE_PATH)
        target_dir = os.path.join(context_root, relative_dir)
        os.makedirs(target_dir, exist_ok=True)

        for file_path in glob.glob(os.path.join(source_dir, "*")):
            if not os.path.isfile(file_path):
                continue
            target = os.path.join(target_dir, os.path.basename(file_path))
            if not os.path.exists(target):
                try:
                    os.link(file_path, target)
                except OSError:
                    shutil.copy2(file_path, target)

    return context_root


def _docker_config_can_record_activity(docker_config):
    activity_dir = os.path.join(docker_config, "buildx", "activity")
    try:
        _ensure_directory(activity_dir)
        probe = os.path.join(activity_dir, f".write-probe-{os.getpid()}")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def _ensure_directory(path):
    """Create a directory without depending on os.makedirs test doubles."""
    Path(path).mkdir(parents=True, exist_ok=True)


def _copy_if_exists(source, target):
    if not os.path.exists(source):
        return
    _ensure_directory(os.path.dirname(target))
    try:
        shutil.copy2(source, target)
    except FileNotFoundError:
        return


def _copy_docker_config_for_buildx(source_config, target_config):
    """Copy stable Docker CLI config needed by buildx, excluding volatile refs."""
    shutil.rmtree(target_config, ignore_errors=True)
    _ensure_directory(target_config)
    _copy_if_exists(
        os.path.join(source_config, "config.json"),
        os.path.join(target_config, "config.json"),
    )
    _copy_if_exists(
        os.path.join(source_config, "buildx", "current"),
        os.path.join(target_config, "buildx", "current"),
    )
    _copy_if_exists(
        os.path.join(source_config, "buildx", ".buildNodeID"),
        os.path.join(target_config, "buildx", ".buildNodeID"),
    )
    source_instances = os.path.join(source_config, "buildx", "instances")
    target_instances = os.path.join(target_config, "buildx", "instances")
    if os.path.isdir(source_instances):
        _ensure_directory(target_instances)
        for filename in os.listdir(source_instances):
            _copy_if_exists(
                os.path.join(source_instances, filename),
                os.path.join(target_instances, filename),
            )


def _source_artifact_docker_env():
    """Return an env with writable Docker CLI state for buildx source builds."""
    env = os.environ.copy()
    docker_config = env.get("DOCKER_CONFIG") or os.path.expanduser("~/.docker")
    if _docker_config_can_record_activity(docker_config):
        return env

    writable_root = os.path.join(_SOFTWARE_PATH, ".docker-config")
    try:
        _ensure_directory(writable_root)
        writable_config = tempfile.mkdtemp(prefix=f"{os.getpid()}-{threading.get_ident()}-", dir=writable_root)
    except OSError:
        writable_root = os.path.join(tempfile.gettempdir(), "ascend-docker-config")
        _ensure_directory(writable_root)
        writable_config = tempfile.mkdtemp(prefix=f"{os.getpid()}-{threading.get_ident()}-", dir=writable_root)
    _copy_docker_config_for_buildx(docker_config, writable_config)
    _ensure_directory(os.path.join(writable_config, "buildx", "activity"))
    os.chmod(writable_config, 0o700)
    env["DOCKER_CONFIG"] = writable_config
    _logger.info("buildx Docker config is read-only, using writable copy: %s", writable_config)
    return env


def _source_artifact_manifest_entry(artifact_name, artifact, device):
    source = artifact.get("source", {})
    source_repo = source.get("url")
    if not source_repo:
        raise RuntimeError(f"{artifact_name} 缺少 source.url 元数据")
    version = _artifact_version(artifact)
    return {
        "name": artifact_name,
        "version": version,
        "script": artifact["build_script"],
        "repo": source_repo,
        "ref": _source_artifact_source_ref(artifact, version),
        "depth": str(source.get("depth", "")),
        "device": _resolve_env_var(os.environ.get("DEVICE", device)),
    }


def _build_source_wheel_artifacts(artifact_names, cpu_arch, device="a2"):
    """Build and cache source-built wheel artifacts with one Docker build container."""
    artifact_names = list(artifact_names)
    if not artifact_names:
        return

    for artifact_name in artifact_names:
        if artifact_name not in _SOURCE_WHEEL_ARTIFACTS:
            raise ValueError(f"不支持的源码构建产物: {artifact_name}")

    cached_artifacts = []
    missing_artifacts = []
    for artifact_name in artifact_names:
        artifact = _SOURCE_WHEEL_ARTIFACTS[artifact_name]
        cache_reuse = artifact.get("cache_reuse", "arch_bound")
        if cache_reuse not in ("arch_bound", "device_bound"):
            raise ValueError(f"不支持的源码构建产物缓存范围: {artifact_name} cache_reuse={cache_reuse}")
        os.makedirs(_artifact_cache_dir(artifact_name, artifact, cpu_arch, device), exist_ok=True)
        if _source_artifact_cache_valid(artifact_name, artifact, cpu_arch, device):
            cached_artifacts.append(artifact_name)
            continue
        missing_artifacts.append(artifact_name)

    container_arch = _container_arch_path(cpu_arch)
    _logger.info(
        "源码构建批次检查: arch=%s device=%s total=%s cached=%s pending=%s",
        container_arch,
        device,
        ",".join(artifact_names),
        ",".join(cached_artifacts) if cached_artifacts else "-",
        ",".join(missing_artifacts) if missing_artifacts else "-",
    )

    if not missing_artifacts:
        return

    output_root = _source_artifact_batch_output_dir(missing_artifacts, cpu_arch, device)
    host_context_dir = _source_artifact_host_context_dir(missing_artifacts, cpu_arch, device)
    if len(missing_artifacts) > 1:
        shutil.rmtree(output_root, ignore_errors=True)
    else:
        shutil.rmtree(os.path.join(output_root, missing_artifacts[0]), ignore_errors=True)
    os.makedirs(output_root, exist_ok=True)

    first_artifact = _SOURCE_WHEEL_ARTIFACTS[missing_artifacts[0]]
    base_image = os.environ.get("SOURCE_ARTIFACT_BASE_IMAGE", first_artifact["source_artifact_build_base"])
    build_args = [
        item
        for name in _SOURCE_ARTIFACT_BUILD_ARGS
        for value in [_source_artifact_build_arg_value(name, device)]
        if value
        for item in ["--build-arg", f"{name}={value}"]
    ]
    manifest = [
        _source_artifact_manifest_entry(artifact_name, _SOURCE_WHEEL_ARTIFACTS[artifact_name], device)
        for artifact_name in missing_artifacts
    ]
    _logger.info(
        "源码构建批次启动: arch=%s device=%s count=%s artifacts=%s output=%s",
        container_arch,
        device,
        len(missing_artifacts),
        ",".join(missing_artifacts),
        output_root,
    )

    command_parts = [
        "docker", "buildx", "build",
        "--platform", f"linux/{container_arch}",
        "--output", f"type=local,dest={output_root}",
        "--provenance=false",
        "--progress=plain",
        "--network=host",
        "--build-context", f"host_tmp={host_context_dir}",
        "--build-arg", f"BASE_IMAGE={base_image}",
        *build_args,
        "--build-arg", f"SOURCE_ARTIFACT={missing_artifacts[0]}",
        "--build-arg", f"SOURCE_ARTIFACT_VERSION={manifest[0]['version']}",
        "--build-arg", f"SOURCE_ARTIFACT_SCRIPT={manifest[0]['script']}",
        "--build-arg", f"SOURCE_REPO={manifest[0]['repo']}",
        "--build-arg", f"SOURCE_REF={manifest[0]['ref']}",
        "--build-arg", f"SOURCE_DEPTH={manifest[0]['depth']}",
        "--build-arg", f"SOURCE_ARTIFACT_MANIFEST={json.dumps(manifest, separators=(',', ':'))}",
        "-f", os.path.join(_PROJECT_ROOT, "dockerfiles", "build-source-artifact.dockerfile"),
        _PROJECT_ROOT,
    ]
    log_prefix = f"source:{container_arch}:{device}:{'+'.join(missing_artifacts)}"
    _run_source_buildx_command(
        " ".join(shlex.quote(str(part)) for part in command_parts),
        log_prefix,
        env=_source_artifact_docker_env(),
    )

    _copy_built_source_artifact_outputs(output_root, missing_artifacts, cpu_arch, device)
    status_failures = _source_artifact_batch_failures(output_root, missing_artifacts)

    missing_patterns = []
    for artifact_name in missing_artifacts:
        artifact = _SOURCE_WHEEL_ARTIFACTS[artifact_name]
        missing_patterns.extend(
            pattern
            for pattern in _source_artifact_required_wheel_patterns(artifact_name, artifact, cpu_arch, device)
            if not any(_valid_wheel(path) for path in glob.glob(pattern))
        )
    if status_failures or missing_patterns:
        details = []
        if status_failures:
            details.append(f"失败状态: {status_failures}")
        if missing_patterns:
            details.append(f"缺失或无效产物: {missing_patterns}")
        raise RuntimeError("源码构建批次未全部成功；已缓存成功产物。 " + "；".join(details))


def _build_source_wheel_artifact(artifact_name, cpu_arch, device="a2"):
    """Build and cache one source-built wheel artifact."""
    return _build_source_wheel_artifacts([artifact_name], cpu_arch, device)


def build_source_wheel_artifacts(artifact_names, cpu_arch, device="a2"):
    """Public batch entrypoint for source-built wheel cache preparation."""
    return _build_source_wheel_artifacts(artifact_names, cpu_arch, device)


def _supported_prepare_steps():
    return set(_DOWNLOAD_ARTIFACTS) | set(_SOURCE_WHEEL_ARTIFACTS)


def _list_prepare_artifacts(index, target_arch=None, device="a2"):
    """Return cache-plan rows for all prepare artifacts declared by one layer."""
    layer = _layer_config_for_index(index)
    if target_arch is None:
        cpu_archs = _supported_cpu_arches()
    else:
        cpu_archs = [_container_to_cpu_arch(target_arch)]

    rows = []
    for step in _prepare_steps_for_layer(layer):
        artifact = _artifact_metadata(step)
        row_cpu_archs = [cpu_archs[0]] if artifact.get("cache_reuse") == "project_bound" else cpu_archs
        for cpu_arch in row_cpu_archs:
            row_device = device if artifact.get("cache_reuse") == "device_bound" else "a2"
            rows.append({
                "layer": int(layer["index"]),
                "layer_name": layer.get("name", ""),
                "artifact": step,
                "kind": artifact.get("strategy", artifact.get("type", "")),
                "method": artifact.get("method", artifact.get("type", "")),
                "cache_reuse": artifact.get("cache_reuse", "arch_bound"),
                "version": _artifact_cache_version(artifact),
                "cpu_arch": cpu_arch,
                "container_arch": _container_arch_path(cpu_arch),
                "device": row_device,
                "cache_dir": _artifact_cache_dir(step, artifact, cpu_arch, row_device),
                "cached": _artifact_cache_exists(step, artifact, cpu_arch, row_device),
            })

    return rows


def _is_source_artifact_prepare_step(step):
    """Return whether a prepare step builds a cached source wheel artifact."""
    return step in _SOURCE_WHEEL_ARTIFACTS


def _is_direct_download_prepare_step(step):
    """Return whether a prepare step downloads or normalizes a binary artifact directly."""
    return step in _DOWNLOAD_ARTIFACTS


def _source_artifact_cache_reuse(step):
    """Return source artifact cache-reuse mode."""
    return _SOURCE_WHEEL_ARTIFACTS.get(step, {}).get("cache_reuse", "arch_bound")


def _run_prepare_step(step, cpu_arch, device="a2"):
    """Execute one host-side artifact prepare step declared in metadata."""
    artifact = _artifact_metadata(step)
    cached = _artifact_cache_exists(step, artifact, cpu_arch, device)
    if cached is True:
        _logger.info(
            "%s cache exists, skip prepare step: arch=%s device=%s cache=%s",
            step,
            _container_arch_path(cpu_arch),
            device if artifact.get("cache_reuse") == "device_bound" else "-",
            _artifact_cache_dir(step, artifact, cpu_arch, device),
        )
        return

    if step in _DOWNLOAD_ARTIFACTS:
        return _run_direct_download_artifact(step, cpu_arch, device)
    if step in _SOURCE_WHEEL_ARTIFACTS:
        return _build_source_wheel_artifact(step, cpu_arch, device)
    raise ValueError(f"不支持的准备步骤: {step}")


CACHE_REUSE_MODES = _CACHE_REUSE_MODES
DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE = _DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE
DOWNLOAD_ARTIFACT_METHODS = _DOWNLOAD_ARTIFACT_METHODS
DOWNLOAD_ARTIFACTS = _DOWNLOAD_ARTIFACTS
SOURCE_WHEEL_ARTIFACTS = _SOURCE_WHEEL_ARTIFACTS
artifact_image_coordinates = _artifact_image_coordinates
container_arch_path = _container_arch_path
container_to_cpu_arch = _container_to_cpu_arch
cpu_to_container_arch = _cpu_to_container_arch
existing_container_arch_path = _existing_container_arch_path
is_direct_download_prepare_step = _is_direct_download_prepare_step
is_source_artifact_prepare_step = _is_source_artifact_prepare_step
layer_artifact_report_rows = _layer_artifact_report_rows
list_prepare_artifacts = _list_prepare_artifacts
layer_artifact_build_args = _layer_artifact_build_args
prepare_steps_for_layer = _prepare_steps_for_layer
resolve_env_var = _resolve_env_var
source_artifact_cache_reuse = _source_artifact_cache_reuse
supported_cpu_arches = _supported_cpu_arches
supported_prepare_steps = _supported_prepare_steps
