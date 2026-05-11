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

from build_context import BASE_UBUNTU_IMAGE, BuildContext
from tools import resolve_env_var

logger = logging.getLogger(__name__)

COMMON_SYSTEM_PARAM = [
    "--provenance=false",
    "--progress=plain",
    "--network=host",
    "--memory=64g",
    "--memory-swap=-1",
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
DEVICE_OPS = {
    "a2": "ascend910b",
    "a3": "ascend910_93",
}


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
    """获取目标镜像名称。arch 参数保留用于兼容旧调用。"""
    del arch
    resolved_tag = resolve_env_var(tag) if tag is not None else ""
    if resolved_tag == "":
        resolved_tag = context.global_tag

    custom_image_name = build_params.get("custom_image_name")
    if custom_image_name:
        image_name = resolve_env_var(custom_image_name)
        device = build_params.get("device")
        if device:
            image_name = f"{image_name}-{device}"
        return f"{context.registry}/{image_name}:{resolved_tag}"

    softwares_with_version = []
    for software in build_params["softwares"]:
        version = context.software_version(software)
        if version:
            softwares_with_version.append(f"{software}{resolve_env_var(version).lower()}")
        else:
            softwares_with_version.append(software)
    return f"{context.registry}/{'-'.join(softwares_with_version)}:{resolved_tag}"


def get_base_image(
    context: BuildContext,
    index: Union[int, str],
    arch: Optional[str],
    device: str,
) -> str:
    """获取基础镜像。"""
    del arch
    normalized_index: Union[int, str] = index
    if index != "test":
        normalized_index = int(index)

    if normalized_index == 1 or normalized_index == "test":
        return BASE_UBUNTU_IMAGE

    build_params = context.get_device_build_params(normalized_index, device)
    base_params = build_params["base"]
    base_image_index = base_params["index"]
    tag = resolve_env_var(base_params.get("tag", ""))
    logger.info(
        "base_image_index: %s, tag: %s, device: %s",
        base_image_index,
        tag,
        device,
    )
    return get_dest_image(
        context,
        context.get_device_build_params(base_image_index, device),
        tag,
    )


def extract_default_version(software_info: Dict[str, Any], key: str) -> str:
    """从 software.json 中提取默认版本值。"""
    logger.info("%s is empty, trying to get default from software.json", key)
    sw_name_base = key.lower().replace("_version", "")
    sw_name_dash = sw_name_base.replace("_", "-")
    sw_name_underscore = sw_name_base.replace("-", "_")

    for sw_name in [sw_name_base, sw_name_dash, sw_name_underscore]:
        if sw_name in software_info:
            version_str = software_info[sw_name]["version"]
            logger.info("%s version from software.json: %s", sw_name, version_str)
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


def generate_description(context: BuildContext, build_params: Dict[str, Any]) -> str:
    """生成镜像描述信息。"""
    parts = []
    for software in build_params.get("softwares", []):
        version = context.software_version(software)
        if version:
            parts.append(f"{software}:{resolve_env_var(version)}")
        else:
            parts.append(software)
    return " | ".join(parts)


def system_params_for_arch(arch: Optional[str]) -> List[str]:
    """获取 buildx 系统参数。"""
    if arch is None:
        system_params = SYSTEM_PARAM_WITH_DOUBLE_ARCH.copy()
    else:
        system_params = [param.replace("DEST_ARCH", arch) for param in SYSTEM_PARAM_WITH_ARCH]
    return system_params + COMMON_SYSTEM_PARAM + ["--no-cache"]


def image_tags(
    context: BuildContext,
    initial_dest_image: str,
    build_params: Dict[str, Any],
    device: str,
) -> tuple:
    """生成 docker -t 参数和最终发布镜像名。"""
    image_build_params = ["-t", initial_dest_image]
    dest_image = initial_dest_image

    if not build_params.get("release_image", False):
        return image_build_params, dest_image

    release_image = f"{context.registry}/ascend-{device}-ubuntu:{context.global_tag}"
    dest_image = release_image
    image_build_params.extend(["-t", release_image])

    if build_params.get("release_latest", False):
        image_build_params.extend(["-t", f"{context.registry}/ascend-{device}-ubuntu:latest"])

    return image_build_params, dest_image


def prepare_dockerfile(context: BuildContext, index: Union[int, str], build_params: Dict[str, Any], device: str) -> str:
    """获取 Dockerfile 路径，并为需要设备替换的镜像生成临时 Dockerfile。"""
    if index == "test":
        return context.dockerfile_path("test.dockerfile")

    dockerfile = context.dockerfile_path(f"{build_params['index']}-{build_params['name']}.dockerfile")
    if int(index) != 4:
        return dockerfile

    os.makedirs(context.tmp_dir, exist_ok=True)
    ops = DEVICE_OPS.get(device, DEVICE_OPS["a2"])
    tmp_dockerfile = os.path.join(context.tmp_dir, f"tmp-{device}.dockerfile")
    with open(dockerfile, "r", encoding="utf-8") as source:
        content = source.read()
    with open(tmp_dockerfile, "w", encoding="utf-8") as target:
        target.write(content.replace("DEVICE_PLACE_HOLDER", ops))
    return tmp_dockerfile


def log_filename(target: str, device: str) -> str:
    """构建日志文件名。"""
    is_device_specific = target in ["4", "5", "6", "7"] and device in ["a2", "a3"]
    return f"{target}-{device}.log" if is_device_specific else f"{target}.log"


def create_image_build_plan(
    context: BuildContext,
    target: Union[int, str],
    arch: Optional[str] = None,
    device: str = "a2",
) -> ImageBuildPlan:
    """生成单镜像构建计划。"""
    target_str = str(target)

    if target_str == "test":
        build_params = context.get_device_build_params("test", device)
        initial_dest_image = f"{context.registry}/test:v1"
        build_args: List[str] = []
    else:
        index = int(target_str)
        build_params = context.get_device_build_params(index, device)
        initial_dest_image = get_dest_image(context, build_params, build_params.get("tag"), arch)
        build_args = get_build_args(context, build_params.get("arg", {}))

    dockerfile = prepare_dockerfile(context, target_str, build_params, device)
    image_build_params, dest_image = image_tags(context, initial_dest_image, build_params, device)
    dest_description = generate_description(context, build_params)
    base_image = get_base_image(context, target_str, arch, device)

    docker_cmd = (
        ["docker", "buildx", "build"]
        + system_params_for_arch(arch)
        + image_build_params
        + build_args
        + [
            "--build-arg", f"BASE_IMAGE={base_image}",
            "--build-arg", f"DEST_IMAGE={dest_image}",
            "--build-arg", f"DEST_DESCRIPTION={dest_description}",
            "--build-arg", f"AUTHOR={AUTHOR}",
            "--build-arg", f"DEVICE={device}",
            "-f", dockerfile,
            context.project_root,
        ]
    )

    return ImageBuildPlan(
        target=target_str,
        device=device,
        dest_image=dest_image,
        dockerfile=dockerfile,
        docker_cmd=docker_cmd,
        build_params=build_params,
        log_filename=log_filename(target_str, device),
    )
