#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Release tag publishing helpers."""
import logging
import subprocess
from dataclasses import dataclass
from typing import Dict, List

from build_system.core.context import BuildContext
from build_system.execution.runner import expected_platforms, image_has_platforms

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReleaseTagPlan:
    """One registry-side release tag update."""

    device: str
    source_image: str
    dest_image: str
    platforms: List[str]
    docker_cmd: List[str]


def release_image_name(context: BuildContext, device: str, tag: str) -> str:
    """Return the public final release image name for one device/tag."""
    release_indices = context.release_indices()
    if not release_indices:
        raise ValueError("未找到最终 release 镜像层配置")
    release_layer = context.get_config(release_indices[0])
    release = release_layer.get("release", {})
    release_name_template = release.get("name", "ascend-{device}-ubuntu")
    release_name = release_name_template.format(device=context.release_device_name(device))
    return f"{context.registry}/{release_name}:{tag}"


def create_release_tag_plan(
    context: BuildContext,
    device: str,
    source_tag: str = None,
    dest_tag: str = "latest",
    arch: str = None,
) -> ReleaseTagPlan:
    """Create the docker imagetools command that moves one release tag."""
    resolved_source_tag = source_tag or context.global_tag
    source_image = release_image_name(context, device, resolved_source_tag)
    dest_image = release_image_name(context, device, dest_tag)
    return ReleaseTagPlan(
        device=device,
        source_image=source_image,
        dest_image=dest_image,
        platforms=expected_platforms(arch),
        docker_cmd=[
            "docker",
            "buildx",
            "imagetools",
            "create",
            "-t",
            dest_image,
            source_image,
        ],
    )


def dry_run_release_plan(context: BuildContext, devices: List[str], arch: str = None) -> Dict:
    """Return a serializable release plan without mutating remote tags."""
    plans = [create_release_tag_plan(context, device, arch=arch) for device in devices]
    return {
        "target": "release",
        "source_tag": context.global_tag,
        "dest_tag": "latest",
        "arch": arch or "multi",
        "devices": devices,
        "plans": [
            {
                "device": plan.device,
                "source_image": plan.source_image,
                "dest_image": plan.dest_image,
                "platforms": plan.platforms,
                "docker_cmd": plan.docker_cmd,
            }
            for plan in plans
        ],
    }


def publish_release_tags(
    context: BuildContext,
    devices: List[str],
    arch: str = None,
) -> bool:
    """Publish latest tags for final release images from the current version tag."""
    success = True
    for device in devices:
        plan = create_release_tag_plan(context, device, arch=arch)
        if not image_has_platforms(plan.source_image, plan.platforms):
            logger.error(
                "源镜像不存在或缺少平台 %s，停止发布: %s",
                ",".join(plan.platforms),
                plan.source_image,
            )
            success = False
            continue

        logger.info(
            "发布 latest 镜像元数据: device=%s source=%s dest=%s",
            plan.device,
            plan.source_image,
            plan.dest_image,
        )
        logger.info("执行命令: %s", " ".join(plan.docker_cmd))
        result = subprocess.run(plan.docker_cmd, check=False)
        if result.returncode != 0:
            logger.error("发布 latest 失败: %s", plan.dest_image)
            success = False
            continue
        if not image_has_platforms(plan.dest_image, plan.platforms):
            logger.error(
                "latest 发布后平台校验失败，缺少 %s: %s",
                ",".join(plan.platforms),
                plan.dest_image,
            )
            success = False
            continue
        logger.info("latest 发布完成: %s -> %s", plan.source_image, plan.dest_image)
    return success
