#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
镜像规划层。

负责把配置数据转换为镜像名称、构建参数、Dockerfile 和 docker buildx 命令。
"""
import logging
import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Union

from build_system.core.context import BASE_UBUNTU_IMAGE, BuildContext
from build_system.artifacts.manager import resolve_env_var

logger = logging.getLogger(__name__)

COMMON_SYSTEM_PARAM = [
    "--provenance=false",
    "--progress=plain",
    "--network=host",
    "--build-arg", "BUILDKIT_KEEP_DIRS=1",
]

SYSTEM_PARAM_WITH_DOUBLE_ARCH = [
    "--platform", "linux/amd64,linux/arm64",
    "--push",
]

SYSTEM_PARAM_WITH_ARCH = [
    "--platform", "linux/DEST_ARCH",
    "--load",
]

AUTHOR = "'Liao lile'"
MULTI_ARCH_PLATFORMS = ["linux/amd64", "linux/arm64"]

# 默认双节点原生 builder 名；支持通过 BUILDX_BUILDER 环境变量动态切换（如单架构原生 CI）。
BUILDER_NAME = os.environ.get("BUILDX_BUILDER", "multi-arch-builder")


def get_builder_name() -> str:
    """Return active buildx builder name dynamically from environment."""
    return os.environ.get("BUILDX_BUILDER", BUILDER_NAME)


def single_arch_push_enabled() -> bool:
    """Return whether single-arch builds should push to registry instead of --load."""
    return os.environ.get("SINGLE_ARCH_PUSH", "0") in ("1", "true", "TRUE", "yes", "YES")


def arch_tag_suffix_enabled() -> bool:
    """Return whether single-arch builds should append -<arch> suffix to image tags."""
    return os.environ.get("ARCH_TAG_SUFFIX", "0") in ("1", "true", "TRUE", "yes", "YES")


def buildx_memory_params() -> List[str]:
    """Return optional memory limit flags for docker buildx (set BUILDX_MEMORY=none on CI)."""
    mem = os.environ.get("BUILDX_MEMORY", "64g").strip()
    if not mem or mem.lower() in ("none", "0", "off", "false"):
        return []
    return [f"--memory={mem}", "--memory-swap=-1"]


def _apply_arch_tag_suffix(image_ref: str, arch: Optional[str]) -> str:
    """Append -<arch> to an image tag when ARCH_TAG_SUFFIX=1 and arch is set."""
    if not arch or not arch_tag_suffix_enabled():
        return image_ref
    suffix = f"-{arch}"
    if image_ref.endswith(suffix):
        return image_ref
    return f"{image_ref}{suffix}" 


@dataclass(frozen=True)
class ImageBuildPlan:
    """单个镜像构建所需的所有静态信息。"""

    target: str
    device: str
    dest_image: str
    dockerfile: str
    docker_cmd: List[str]
    build_params: Dict[str, Any]
    log_filename: str


def get_dest_image(
    context: BuildContext,
    build_params: Dict[str, Any],
    tag: Optional[str],
    arch: Optional[str] = None,
) -> str:
    """获取目标镜像名称。"""
    resolved_tag = resolve_env_var(tag) if tag is not None else ""
    if resolved_tag == "":
        resolved_tag = context.global_tag

    custom_image_name = build_params.get("custom_image_name")
    if custom_image_name:
        image_name = resolve_env_var(custom_image_name)
        device_bound = build_params.get("device_bound")
        if device_bound:
            image_name = f"{image_name}-{device_bound}"
        return _apply_arch_tag_suffix(f"{context.registry}/{image_name}:{resolved_tag}", arch)

    image_name = build_params["name"]
    device_bound = build_params.get("device_bound")
    try:
        is_device_variant = context.has_device_variant(build_params["index"])
    except KeyError:
        is_device_variant = False
    if device_bound and is_device_variant:
        image_name = f"{image_name}-{device_bound}"
    return _apply_arch_tag_suffix(f"{context.registry}/{image_name}:{resolved_tag}", arch)


def get_base_image(
    context: BuildContext,
    index: Union[int, str],
    device: str,
    arch: Optional[str] = None,
) -> str:
    """获取基础镜像。"""
    normalized_index = int(index)

    if normalized_index == 1:
        return BASE_UBUNTU_IMAGE

    build_params = context.get_device_build_params(normalized_index, device)
    base_params = build_params["base"]
    base_image_index = base_params["index"]
    tag = resolve_env_var(base_params.get("tag", ""))
    logger.debug(
        "base image resolved: target=%s base_image_index=%s tag=%s device=%s",
        normalized_index,
        base_image_index,
        tag,
        device,
    )
    return get_dest_image(
        context,
        context.get_device_build_params(base_image_index, device),
        tag,
        arch=arch,
    )


def extract_default_version(software_info: Dict[str, Any], key: str) -> str:
    """从合并后的软件坐标中提取默认版本值。"""
    logger.info("%s is empty, trying to get default from software coordinates", key)
    sw_name_base = key.lower().replace("_version", "")
    sw_name_dash = sw_name_base.replace("_", "-")
    sw_name_underscore = sw_name_base.replace("-", "_")

    for sw_name in [sw_name_base, sw_name_dash, sw_name_underscore]:
        if sw_name in software_info:
            version_str = software_info[sw_name]["version"]
            logger.info("%s version from software coordinates: %s", sw_name, version_str)
            if f"${key}:-" in version_str:
                resolved_value = version_str.split(f"${key}:-")[1].split("}")[0]
            else:
                resolved_value = resolve_env_var(version_str)
            logger.info("Resolved default %s: %s", key, resolved_value)
            return resolved_value

    for sw_name, sw_info in software_info.items():
        if not isinstance(sw_info, dict) or "version" not in sw_info:
            continue

        version = sw_info["version"]
        if f"${key}:-" in version:
            pattern = r"\$\{" + re.escape(key) + r":-([^}]*)\}"
            match = re.search(pattern, version)
            if match:
                resolved_value = match.group(1)
                logger.info("Extracted default %s from %s: %s", key, sw_name, resolved_value)
                return resolved_value
        if f"${key}" in version:
            resolved_value = resolve_env_var(version)
            if resolved_value:
                logger.info("Resolved %s from %s: %s", key, sw_name, resolved_value)
                return resolved_value
    return ""


def get_build_args(context: BuildContext, key_value: Dict[str, str]) -> List[str]:
    """获取 docker build-arg 参数。"""
    build_args: List[str] = []
    for key, value in key_value.items():
        resolved_value = resolve_env_var(value)
        logger.info(
            "Processing key: %s, value: %s, resolved_value: %s",
            key,
            value,
            resolved_value,
        )
        if not resolved_value:
            resolved_value = extract_default_version(context.software_data, key)
        build_args.extend(["--build-arg", f"{key}={resolved_value}"])

    logger.info("Final build args: %s", build_args)
    return build_args


def docker_build_cache_disabled() -> bool:
    """Return whether Docker/BuildKit cache should be bypassed."""
    return os.environ.get("DISABLE_DOCKER_BUILD_CACHE", "0") in ("1", "true", "TRUE", "yes", "YES")


def registry_build_cache_enabled() -> bool:
    """Return whether registry-backed BuildKit cache metadata should be used."""
    return os.environ.get("ENABLE_REGISTRY_BUILD_CACHE", "0") not in ("0", "false", "FALSE", "no", "NO")


def registry_cache_ref(context: BuildContext, target: Union[int, str], arch: Optional[str], device: str) -> str:
    """Build a stable registry cache ref for one target/device/arch plan."""
    arch_part = arch or "multi"
    device_part = device if context.has_device_variant(target) else "common"
    tag = f"{context.global_tag}-index{target}-{device_part}-{arch_part}"
    tag = re.sub(r"[^A-Za-z0-9_.-]", "-", tag)
    prefix = os.environ.get("BUILD_CACHE_REF_PREFIX", f"{context.registry}/build-cache")
    return f"{prefix}:{tag}"


def build_cache_params(context: BuildContext, target: Union[int, str], arch: Optional[str], device: str) -> List[str]:
    """Return registry cache args for docker buildx."""
    if docker_build_cache_disabled() or not registry_build_cache_enabled():
        return []
    cache_ref = registry_cache_ref(context, target, arch, device)
    return [
        "--cache-from", f"type=registry,ref={cache_ref}",
        "--cache-to", f"type=registry,ref={cache_ref},mode=min",
    ]


def system_params_for_arch(arch: Optional[str]) -> List[str]:
    """获取 buildx 系统参数。"""
    if arch is None:
        system_params = SYSTEM_PARAM_WITH_DOUBLE_ARCH.copy()
    elif single_arch_push_enabled():
        system_params = ["--platform", f"linux/{arch}", "--push"]
    else:
        system_params = [param.replace("DEST_ARCH", arch) for param in SYSTEM_PARAM_WITH_ARCH]

    params = system_params + COMMON_SYSTEM_PARAM + buildx_memory_params()
    if docker_build_cache_disabled():
        params.append("--no-cache")
    return params


def image_tags(
    context: BuildContext,
    initial_dest_image: str,
    build_params: Dict[str, Any],
    device: str,
    arch: Optional[str] = None,
) -> tuple:
    """生成 docker -t 参数和最终发布镜像名。"""
    image_build_params = ["-t", initial_dest_image]
    dest_image = initial_dest_image

    if not build_params.get("release_image", False):
        return image_build_params, dest_image

    release = build_params.get("release", {})
    release_name_template = release.get("name", "ascend-{device}-ubuntu")
    release_name = release_name_template.format(device=context.release_device_name(device))
    release_tags = release.get("tags")
    if release_tags is None:
        release_tags = [context.global_tag]
        if build_params.get("release_latest", False):
            release_tags.append("latest")

    resolved_tags = []
    for tag in release_tags:
        resolved_tag = resolve_env_var(tag)
        if not resolved_tag or resolved_tag == "${GLOBAL_TAG}":
            resolved_tag = context.global_tag
        resolved_tags.append(resolved_tag)

    release_image = _apply_arch_tag_suffix(
        f"{context.registry}/{release_name}:{resolved_tags[0]}", arch
    )
    dest_image = release_image
    image_build_params.extend(["-t", release_image])

    for tag in resolved_tags[1:]:
        image_build_params.extend([
            "-t",
            _apply_arch_tag_suffix(f"{context.registry}/{release_name}:{tag}", arch),
        ])

    return image_build_params, dest_image


def prepare_dockerfile(context: BuildContext, index: Union[int, str], build_params: Dict[str, Any], device: str) -> str:
    """获取 Dockerfile 路径。设备差异通过构建参数传入 Dockerfile。"""
    del index, device
    dockerfile = context.dockerfile_path(f"{build_params['index']}-{build_params['name']}.dockerfile")
    return dockerfile


def log_filename(context: BuildContext, target: str, device: str) -> str:
    """构建日志文件名。"""
    is_device_specific = context.has_device_variant(target) and device in context.enabled_devices()
    return f"{target}-{device}.log" if is_device_specific else f"{target}.log"


def create_image_build_plan(
    context: BuildContext,
    target: Union[int, str],
    arch: Optional[str] = None,
    device: str = "a2",
) -> ImageBuildPlan:
    """生成单镜像构建计划。"""
    target_str = str(target)

    index = int(target_str)
    build_params = context.get_device_build_params(index, device)
    initial_dest_image = get_dest_image(context, build_params, build_params.get("tag"), arch=arch)
    build_args = get_build_args(context, build_params.get("arg", {}))

    dockerfile = prepare_dockerfile(context, target_str, build_params, device)
    image_build_params, dest_image = image_tags(context, initial_dest_image, build_params, device, arch=arch)
    base_image = get_base_image(context, target_str, device, arch=arch)

    builder_name = get_builder_name()
    builder_args = ["--builder", builder_name] if builder_name and builder_name != "default" else []

    # Build base docker command
    docker_cmd = (
        ["docker", "buildx", "build"]
        + builder_args
        + system_params_for_arch(arch)
        + build_cache_params(context, target_str, arch, device)
        + image_build_params
        + build_args
        + [
            "--build-arg", f"BASE_IMAGE={base_image}",
            "--build-arg", f"DEST_IMAGE={dest_image}",
            "--build-arg", f"AUTHOR={AUTHOR}",
            "--build-arg", f"DEVICE={device}",
            "--build-arg", f"BUILD_VERSION={context.global_tag}",
        ]
    )
    
    # Add CANN-specific build args only for NPU devices (a2, a3, a5)
    if device in context.enabled_devices():
        docker_cmd.extend([
            "--build-arg", f"CANN_OPS_PACKAGE={context.cann_ops_package(device)}",
            "--build-arg", f"CANN_CHIP={context.cann_chip(device)}",
        ])
    
    docker_cmd.extend([
        "-f", dockerfile,
        context.project_root,
    ])

    return ImageBuildPlan(
        target=target_str,
        device=device,
        dest_image=dest_image,
        dockerfile=dockerfile,
        docker_cmd=docker_cmd,
        build_params=build_params,
        log_filename=log_filename(context, target_str, device),
    )
