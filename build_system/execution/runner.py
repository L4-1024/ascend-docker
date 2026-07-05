#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
构建执行层。

负责构建前准备、元信息输出、Docker 命令执行和日志落盘。
"""
import logging
import os
import subprocess
from typing import List
import time
from contextlib import contextmanager
from typing import Any, Dict, Iterable, Optional

from build_system.core.context import BuildContext
from build_system.planning.image import get_base_image
from build_system.planning.image import extract_default_version
from build_system.planning.image import get_dest_image
from build_system.planning.image import ImageBuildPlan, create_image_build_plan
from build_system.planning.image import MULTI_ARCH_PLATFORMS
from build_system.artifacts.manager import layer_artifact_report_rows
from build_system.artifacts.manager import prepare_build_dependencies
from build_system.artifacts.manager import resolve_env_var

logger = logging.getLogger(__name__)


def expected_platforms(arch: str = None):
    """Return platform manifests required for a completed target image."""
    return [f"linux/{arch}"] if arch else MULTI_ARCH_PLATFORMS


def image_has_platforms(image: str, platforms) -> bool:
    """Check whether a registry image already contains all expected platforms."""
    result = subprocess.run(
        ["docker", "buildx", "imagetools", "inspect", image],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return False
    return all(platform in result.stdout for platform in platforms)


def should_skip_existing_image(plan: ImageBuildPlan, arch: str = None, force: bool = False) -> bool:
    """Return true when a target image already exists and no rebuild was requested."""
    if force:
        return False
    platforms = expected_platforms(arch)
    if image_has_platforms(plan.dest_image, platforms):
        logger.info("镜像已存在且包含平台 %s，跳过构建: %s", ",".join(platforms), plan.dest_image)
        return True
    return False


@contextmanager
def prepare_environment(context: BuildContext, target: str, device: str):
    """Expose build-layer context to prepare steps that need Docker artifact builds."""
    build_params = context.get_device_build_params(target, device)
    layer_args = build_params.get("arg", {})
    keys = ["SOURCE_ARTIFACT_BASE_IMAGE", "DEVICE", *layer_args.keys()]
    previous = {key: os.environ.get(key) for key in keys}
    values = {
        "SOURCE_ARTIFACT_BASE_IMAGE": get_base_image(context, target, device),
        "DEVICE": device,
    }
    for key, value in layer_args.items():
        resolved_value = resolve_env_var(value)
        values[key] = resolved_value or extract_default_version(context.software_data, key)
    for key, value in values.items():
        if value:
            os.environ[key] = value
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def write_ascend_install_md(
    context: BuildContext,
    dest_image: Optional[str] = None,
    build_params: Optional[Dict[str, Any]] = None,
    targets: Optional[Iterable[str]] = None,
    device: str = "a2",
) -> None:
    """生成 ascend_install.md 文件，记录镜像信息及软件清单。"""
    os.makedirs(context.tmp_dir, exist_ok=True)
    md_path = os.path.join(context.tmp_dir, "ascend_install.md")
    all_indices_set = set(context.all_indices())
    selected_targets = [t for t in (targets or context.all_indices()) if t in all_indices_set]
    selected_layers = [context.get_config(target) for target in selected_targets]

    with open(md_path, "w", encoding="utf-8") as f:
        f.write("# Ascend Docker Image Install Info\n\n")
        f.write(f"**生成时间:** {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime())}\n\n")
        if dest_image:
            f.write("## 一键获取镜像\n\n")
            f.write(f"```bash\ndocker pull {dest_image}\n```\n\n")

        f.write("## 镜像坐标\n\n")
        f.write("| 层 | 镜像 | 基础镜像 | 设备 |\n")
        f.write("|----|------|----------|------|\n")
        for layer in selected_layers:
            layer_device = device if context.has_device_variant(layer["index"]) else "a2"
            layer_params = context.get_device_build_params(layer["index"], layer_device)
            layer_image = get_dest_image(context, layer_params, layer_params.get("tag"))
            if dest_image and build_params and layer["index"] == build_params.get("index"):
                layer_image = dest_image
            base_image = get_base_image(context, layer["index"], layer_device)
            display_device = layer_device if context.has_device_variant(layer["index"]) else "-"
            f.write(
                f"| {layer['index']}-{layer.get('name', '')} | {layer_image} | "
                f"{base_image} | {display_device} |\n"
            )
        f.write("\n")

        f.write("## 分层软件缓存信息\n\n")
        for layer in selected_layers:
            rows = layer_artifact_report_rows(layer)
            if not rows:
                continue
            f.write(f"### {layer['index']}-{layer.get('name', '')}\n\n")
            f.write("| 软件/产物 | 类型 | 获取方式 | 复用范围 | 版本 | 来源 |\n")
            f.write("|-----------|------|----------|----------|------|------|\n")
            for row in rows:
                f.write(
                    f"| {row['artifact']} | {row['kind']} | {row['method']} | "
                    f"{row['cache_reuse']} | {row['version']} | {row['source']} |\n"
                )
            f.write("\n")

        f.write("## 软件信息\n")
        f.write("| 软件名称 | 版本 | 备注 |\n")
        f.write("|----------|------|------|\n")
        for software in sorted(context.software_data):
            version = context.software_version(software) or "-"
            description = context.software_description(software)
            f.write(f"| {software} | {version} | {description} |\n")

    image_path = os.path.join(context.tmp_dir, "image.info")
    with open(image_path, "w", encoding="utf-8") as f:
        f.write(f"{dest_image or ''}\n")


def execute_build_plan(context: BuildContext, plan: ImageBuildPlan) -> bool:
    """执行单镜像构建计划。"""
    logger.info("开始构建镜像: %s，设备类型: %s", plan.dest_image, plan.device)
    write_ascend_install_md(
        context,
        plan.dest_image,
        plan.build_params,
        targets=context.expand_target_final_layers([plan.target]),
        device=plan.device,
    )
    _stage_layer_artifacts(context, plan)
    logger.info("\n执行命令: %s", " ".join(plan.docker_cmd))

    start_time = time.time()
    os.makedirs(context.logs_dir, exist_ok=True)
    log_path = os.path.join(context.logs_dir, plan.log_filename)

    try:
        with open(log_path, "a", encoding="utf-8") as log_file:
            # Set DOCKER_BUILDKIT=1 to ensure BuildKit features work
            build_env = os.environ.copy()
            build_env["DOCKER_BUILDKIT"] = "1"
            
            result = subprocess.run(
                plan.docker_cmd,
                stdout=log_file,
                stderr=log_file,
                check=False,
                env=build_env,
            )
            timestamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
            log_file.write(f"\n--- 构建结果 [{timestamp}] ---\n")
            log_file.write(f"构建耗时: {int(time.time() - start_time)} 秒\n")
            log_file.write(f"构建状态: {'成功' if result.returncode == 0 else '失败'}\n")
            log_file.write(f"返回码: {result.returncode}\n")
            log_file.write(f"构建命令: {' '.join(result.args)}\n")
            if result.stdout is not None:
                log_file.write(f"标准输出: {result.stdout}\n")
            if result.stderr is not None:
                log_file.write(f"标准错误: {result.stderr}\n")
    except Exception as exc:
        logger.error("执行Docker命令时发生异常: %s", exc)
        return False

    if result.returncode != 0:
        logger.error("镜像 %s 构建失败，请查看 %s 获取详细信息", plan.dest_image, plan.log_filename)
        return False

    elapsed_time = int(time.time() - start_time)
    logger.info(
        "\n=====================%s  镜像 %s 构建完成，耗时 %s 秒 ======================== \n",
        plan.target,
        plan.dest_image,
        elapsed_time,
    )
    return True


def build_single_image(
    context: BuildContext,
    target: str,
    arch: str = None,
    device: str = "a2",
    force: bool = False,
    prepare: bool = True,
) -> bool:
    """准备并构建单个镜像。"""
    plan = create_image_build_plan(context, target, arch, device)
    if should_skip_existing_image(plan, arch, force):
        return True

    with prepare_environment(context, target, device):
        if prepare:
            prepare_build_dependencies(
                int(target),
                arch,
                device,
            )
        return execute_build_plan(context, plan)


def generate_build_report(context: BuildContext, results: Dict[str, bool], 
                         targets: List[str], devices: List[str], 
                         arch: str = "") -> str:
    """Generate a structured JSON build report.
    
    Args:
        context: Build context
        results: Dict mapping "layer-device" to success status
        targets: List of target layer indices
        devices: List of devices
        arch: Architecture (empty for multi-arch)
    
    Returns:
        Path to the generated report file
    """
    from build_system.execution.report import BuildReportCollector
    
    collector = BuildReportCollector(targets, devices, arch)
    
    for key, success in results.items():
        parts = key.split("-", 1)
        if len(parts) == 2:
            layer, device = parts
        else:
            layer = parts[0]
            device = "common"
        
        collector.add_layer_result(
            layer=layer,
            device=device,
            arch=arch or "multi",
            success=success,
            duration=0.0,  # TODO: track actual duration
            error_message="" if success else "Build failed",
        )
    
    return collector.save(context.logs_dir)


def _stage_layer_artifacts(context: BuildContext, plan: ImageBuildPlan) -> None:
    """Stage artifacts for one layer into stage/{version}/{layer}/{arch}/."""
    try:
        from build_system.stage import stage_artifacts_for_build
        
        target_layers = [plan.target]
        device = plan.device
        arch = None

        # Extract arch from docker_cmd if present. Multi-arch builds use a
        # compound platform like "linux/amd64,linux/arm64"; in that case pass
        # arch=None so staging prepares every arch (amd64/ and arm64/), matching
        # the dockerfile's per-${TARGETARCH} COPY.
        for i, arg in enumerate(plan.docker_cmd):
            if arg == "--platform" and i + 1 < len(plan.docker_cmd):
                platform = plan.docker_cmd[i + 1]
                if "," in platform:
                    arch = None
                elif "/" in platform:
                    arch = platform.split("/")[1]
                break
        
        stage_root = stage_artifacts_for_build(
            target_layers=target_layers,
            device=device,
            arch=arch,
            project_root=context.project_root,
        )
        logger.info("Staged artifacts for layer %s: %s", plan.target, stage_root)
    except Exception as e:
        logger.warning("Failed to stage artifacts for layer %s: %s", plan.target, e)
