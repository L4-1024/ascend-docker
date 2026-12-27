#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
构建执行层。

负责构建前准备、元信息输出、Docker 命令执行和日志落盘。
"""
import logging
import os
import subprocess
import threading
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
_PREPARE_ENV_LOCK = threading.RLock()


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
    if all(platform in result.stdout for platform in platforms):
        return True
    # Single-arch OCI manifests (built with --provenance=false) omit the platform
    # field from default imagetools text output; treat matching -<arch> tags as present.
    if len(platforms) == 1 and platforms[0].startswith("linux/"):
        target_arch = platforms[0].split("/", 1)[1]
        if image.endswith(f"-{target_arch}"):
            return True
    return False


def auto_merge_manifest_enabled() -> bool:
    """Return whether per-layer automatic multi-arch manifest merge is enabled."""
    return os.environ.get("AUTO_MERGE_MANIFEST", "0") in ("1", "true", "TRUE", "yes", "YES")


def maybe_merge_multiarch_manifest(dest_image: str, arch: Optional[str]) -> bool:
    """If peer arch image already exists on registry, merge both into unified manifest."""
    if not auto_merge_manifest_enabled() or not arch or arch not in ("amd64", "arm64"):
        return False
    suffix = f"-{arch}"
    if not dest_image.endswith(suffix):
        return False

    base_image = dest_image[:-len(suffix)]
    peer_arch = "arm64" if arch == "amd64" else "amd64"
    peer_ref = f"{base_image}-{peer_arch}"

    if not image_has_platforms(peer_ref, expected_platforms(peer_arch)):
        logger.info("对端架构镜像尚未就绪，暂不合并 manifest（待对端完成后自动合并）: %s", peer_ref)
        return False

    amd64_ref = f"{base_image}-amd64"
    arm64_ref = f"{base_image}-arm64"
    cmd = ["docker", "buildx", "imagetools", "create", "-t", base_image, amd64_ref, arm64_ref]
    logger.info("检测到双架构镜像均已就绪，自动合并 manifest: %s", base_image)
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
    if result.returncode != 0:
        logger.warning(
            "自动合并 manifest 失败 (%s): %s",
            base_image,
            (result.stderr or result.stdout or "").strip(),
        )
        return False
    logger.info("自动合并 manifest 成功: %s (%s + %s)", base_image, amd64_ref, arm64_ref)
    return True


def should_skip_existing_image(plan: ImageBuildPlan, arch: str = None, force: bool = False) -> bool:
    """Return true when a target image already exists and no rebuild was requested."""
    if force:
        return False
    platforms = expected_platforms(arch)
    if image_has_platforms(plan.dest_image, platforms):
        logger.info("镜像已存在且包含平台 %s，跳过构建: %s", ",".join(platforms), plan.dest_image)
        return True
    return False


def build_layer_env_overrides(context: BuildContext, target: str, device: str) -> Dict[str, str]:
    """Compute per-layer environment overrides without mutating process-wide os.environ."""
    build_params = context.get_device_build_params(target, device)
    layer_args = build_params.get("arg", {})
    values: Dict[str, str] = {
        "SOURCE_ARTIFACT_BASE_IMAGE": get_base_image(context, target, device),
        "DEVICE": device,
    }
    for key, value in layer_args.items():
        resolved_value = resolve_env_var(value)
        resolved = resolved_value or extract_default_version(context.software_data, key)
        if resolved:
            values[key] = resolved
    return {k: v for k, v in values.items() if v}


@contextmanager
def prepare_environment(context: BuildContext, target: str, device: str):
    """Expose build-layer context to prepare steps safely under a re-entrant lock."""
    values = build_layer_env_overrides(context, target, device)
    with _PREPARE_ENV_LOCK:
        previous = {key: os.environ.get(key) for key in values}
        for key, value in values.items():
            os.environ[key] = value
        try:
            yield
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def _extract_plan_arches(docker_cmd: Iterable[str]) -> List[str]:
    """从 docker buildx 命令参数中提取目标容器架构列表（amd64/arm64）。"""
    cmd_list = list(docker_cmd)
    platforms_raw = ""
    for idx, token in enumerate(cmd_list):
        if token == "--platform" and idx + 1 < len(cmd_list):
            platforms_raw = cmd_list[idx + 1]
            break
        if token.startswith("--platform="):
            platforms_raw = token.split("=", 1)[1]
            break

    arches: List[str] = []
    for item in platforms_raw.split(","):
        item = item.strip()
        if not item:
            continue
        arch = item.split("/")[-1].strip()
        if arch and arch not in arches:
            arches.append(arch)
    return arches or ["amd64", "arm64"]


def _normalize_container_arch(arch: Optional[str]) -> Optional[str]:
    if not arch:
        return None
    mapping = {
        "amd64": "amd64",
        "x86_64": "amd64",
        "arm64": "arm64",
        "aarch64": "arm64",
    }
    return mapping.get(arch.strip().lower(), arch.strip().lower())


def write_ascend_install_md(
    context: BuildContext,
    dest_image: Optional[str] = None,
    build_params: Optional[Dict[str, Any]] = None,
    targets: Optional[Iterable[str]] = None,
    device: str = "a2",
    arch: Optional[str] = None,
) -> List[str]:
    """生成按设备与架构隔离的 ascend_install.md 文件，记录镜像信息及软件清单。

    每个 (device, arch) 组合独立落盘到:
      cache/ascend_install/{device}/{arch}/ascend_install.md
    同时保留根目录 cache/ascend_install.md 兼容旧脚本读取。
    当 arch 为 None 时，自动为全部支持的容器架构（amd64/arm64）分别生成。
    """
    from build_system.artifacts.metadata import load_layer_software_index
    from build_system.artifacts.paths import (
        container_to_cpu_arch,
        cpu_to_container_arch,
        supported_cpu_arches,
    )

    os.makedirs(context.tmp_dir, exist_ok=True)
    all_indices_set = set(context.all_indices())
    selected_targets = [t for t in (targets or context.all_indices()) if t in all_indices_set]
    selected_layers = [context.get_config(target) for target in selected_targets]
    device_info = context.devices_data.get(device, {})

    normalized_arch = _normalize_container_arch(arch)
    if normalized_arch:
        target_arches = [normalized_arch]
    else:
        target_arches = [cpu_to_container_arch(c) for c in supported_cpu_arches()]

    written_paths: List[str] = []
    for container_arch in target_arches:
        cpu_arch = container_to_cpu_arch(container_arch) or (
            "x86_64" if container_arch == "amd64" else "aarch64"
        )
        scoped_dir = os.path.join(context.tmp_dir, "ascend_install", device, container_arch)
        os.makedirs(scoped_dir, exist_ok=True)
        md_path = os.path.join(scoped_dir, "ascend_install.md")
        _write_single_ascend_install_md(
            context=context,
            md_path=md_path,
            dest_image=dest_image,
            build_params=build_params,
            selected_layers=selected_layers,
            device=device,
            device_info=device_info,
            cpu_arch=cpu_arch,
            container_arch=container_arch,
        )
        written_paths.append(md_path)

    # 兼容保留根目录 cache/ascend_install.md（写入当前主目标的最后一份）
    if written_paths:
        legacy_path = os.path.join(context.tmp_dir, "ascend_install.md")
        with open(written_paths[0], "r", encoding="utf-8") as src, open(
            legacy_path, "w", encoding="utf-8"
        ) as dst:
            dst.write(src.read())

    # image.info 保留为构建产物（仅含 docker pull 坐标），供脚本快速读取
    image_path = os.path.join(context.tmp_dir, "image.info")
    with open(image_path, "w", encoding="utf-8") as f:
        f.write(f"{dest_image or ''}\n")

    return written_paths


def _write_single_ascend_install_md(
    context: BuildContext,
    md_path: str,
    dest_image: Optional[str],
    build_params: Optional[Dict[str, Any]],
    selected_layers: List[Dict[str, Any]],
    device: str,
    device_info: Dict[str, Any],
    cpu_arch: str,
    container_arch: str,
) -> None:
    from build_system.artifacts.metadata import load_layer_software_index

    with open(md_path, "w", encoding="utf-8") as f:
        f.write("# Ascend Docker Image Install Info\n\n")
        f.write(f"**生成时间:** {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime())}\n\n")

        # 设备和架构信息
        f.write("## 构建目标\n\n")
        f.write(f"| 属性 | 值 |\n")
        f.write(f"|------|----|\n")
        f.write(f"| 设备 | {device} ({device_info.get('description', device)}) |\n")
        f.write(f"| 芯片 | {device_info.get('chip', '-')} |\n")
        f.write(f"| SOC 版本 | {device_info.get('soc_version', '-')} |\n")
        f.write(f"| CPU 架构 | {cpu_arch} |\n")
        f.write(f"| 容器架构 | {container_arch} |\n")
        f.write(f"| CANN Ops 包 | {device_info.get('cann_ops_package', '-')} |\n")
        f.write(f"| 发布后缀 | {device_info.get('release_suffix', device)} |\n")
        f.write("\n")

        if dest_image:
            f.write("## 一键获取镜像\n\n")
            f.write(f"```bash\ndocker pull {dest_image}\n```\n\n")

        f.write("## 镜像坐标\n\n")
        f.write("| 层 | 镜像 | 基础镜像 | 设备 |\n")
        f.write("|----|------|----------|------|\n")
        for layer in selected_layers:
            layer_device = device if context.has_device_variant(layer["index"]) else device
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

        # 合并所有 software.json 的软件信息（替代原 global-config.json 坐标）
        f.write("## 软件信息\n")
        f.write("| 软件名称 | 版本 | 复用范围 | 描述 | 主页 |\n")
        f.write("|----------|------|----------|------|------|\n")
        all_software = {}
        for layer in selected_layers:
            layer_sw = load_layer_software_index(layer)
            for name, info in layer_sw.items():
                if name not in all_software:
                    all_software[name] = info
        # 补充 global-config.json 中的坐标（如 global_tag, ubuntu）
        for name, info in context.software_data.items():
            if name not in all_software:
                all_software[name] = info
        for name in sorted(all_software):
            info = all_software[name]
            version = resolve_env_var(info.get("version", "-")) or "-"
            cache_reuse = info.get("cache_reuse", "-")
            description = info.get("description", context.software_description(name))
            homepage = info.get("homepage", "-")
            f.write(f"| {name} | {version} | {cache_reuse} | {description} | {homepage} |\n")




def execute_build_plan(
    context: BuildContext,
    plan: ImageBuildPlan,
    max_retries: int = 0,
    extra_env: Optional[Dict[str, str]] = None,
) -> bool:
    """执行单镜像构建计划，支持自动重试。

    Args:
        context: 构建上下文
        plan: 镜像构建计划
        max_retries: 最大重试次数（默认 0，即不自动重试）
        extra_env: 仅作用于本次子进程的附加环境变量（避免并发污染全局 os.environ）
    """
    logger.info("开始构建镜像: %s，设备类型: %s", plan.dest_image, plan.device)
    for target_arch in _extract_plan_arches(plan.docker_cmd):
        write_ascend_install_md(
            context,
            plan.dest_image,
            plan.build_params,
            targets=context.expand_target_final_layers([plan.target]),
            device=plan.device,
            arch=target_arch,
        )
    _stage_layer_artifacts(context, plan)
    logger.info("\n执行命令: %s", " ".join(plan.docker_cmd))

    start_time = time.time()
    os.makedirs(context.logs_dir, exist_ok=True)
    log_path = os.path.join(context.logs_dir, plan.log_filename)

    for attempt in range(max_retries + 1):
        attempt_start_time = time.time()
        if attempt > 0:
            logger.info("第 %d 次重试（共 %d 次）...", attempt, max_retries)
        
        try:
            with open(log_path, "a", encoding="utf-8") as log_file:
                # Set DOCKER_BUILDKIT=1 to ensure BuildKit features work
                build_env = os.environ.copy()
                if extra_env:
                    build_env.update(extra_env)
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
                log_file.write(f"构建耗时: {int(time.time() - attempt_start_time)} 秒\n")
                log_file.write(f"构建状态: {'成功' if result.returncode == 0 else '失败'}\n")
                log_file.write(f"返回码: {result.returncode}\n")
                log_file.write(f"构建命令: {' '.join(result.args)}\n")
                if result.stdout is not None:
                    log_file.write(f"标准输出: {result.stdout}\n")
                if result.stderr is not None:
                    log_file.write(f"标准错误: {result.stderr}\n")
        except Exception as exc:
            logger.error("执行Docker命令时发生异常: %s", exc)
            if attempt < max_retries:
                continue
            return False

        if result.returncode == 0:
            elapsed_time = int(time.time() - start_time)
            logger.info(
                "\n=====================%s  镜像 %s 构建完成，耗时 %s 秒 ======================== \n",
                plan.target,
                plan.dest_image,
                elapsed_time,
            )
            arches = _extract_plan_arches(plan.docker_cmd)
            if len(arches) == 1:
                maybe_merge_multiarch_manifest(plan.dest_image, arches[0])
            return True
        
        # 构建失败
        if attempt < max_retries:
            logger.warning("镜像 %s 构建失败（第 %d 次尝试），准备重试...", plan.dest_image, attempt + 1)
        else:
            logger.error("镜像 %s 构建失败（已重试 %d 次），请查看 %s 获取详细信息", 
                        plan.dest_image, max_retries, plan.log_filename)
    
    return False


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
        maybe_merge_multiarch_manifest(plan.dest_image, arch)
        return True

    extra_env = build_layer_env_overrides(context, target, device)
    if prepare:
        with prepare_environment(context, target, device):
            prepare_build_dependencies(
                int(target),
                arch,
                device,
            )
    return execute_build_plan(context, plan, extra_env=extra_env)


def generate_build_report(
    context: BuildContext,
    results: Dict[str, bool],
    targets: List[str],
    devices: List[str],
    arch: str = "",
    durations: Optional[Dict[str, float]] = None,
) -> str:
    """Generate a structured JSON build report and refresh logs/build-report-latest.json."""
    from build_system.execution.report import BuildReportCollector

    collector = BuildReportCollector(targets, devices, arch or "multi")
    durations = durations or {}

    for key, success in results.items():
        parts = key.split("-", 1)
        if len(parts) == 2:
            layer, device = parts
        else:
            layer = parts[0]
            device = devices[0] if len(devices) == 1 else "common"

        plan_device = device if device != "common" else (devices[0] if devices else "a2")
        plan = create_image_build_plan(context, layer, arch or None, plan_device)
        collector.add_layer_result(
            layer=layer,
            device=device,
            arch=arch or "multi",
            success=success,
            duration=round(durations.get(key, durations.get(layer, 0.0)), 2),
            image_name=plan.dest_image,
            log_file=os.path.join(context.logs_dir, plan.log_filename),
            error_message="" if success else "Build failed",
        )

    return collector.save(context.logs_dir)


def _stage_layer_artifacts(context: BuildContext, plan: ImageBuildPlan) -> None:
    """Stage artifacts for one layer into stage/{version}/{layer}/{arch}/."""
    if os.environ.get("ASCEND_SKIP_INTERNAL_STAGE", "0") in ("1", "true", "TRUE", "yes", "YES"):
        logger.info("Skipping internal staging for layer %s (ASCEND_SKIP_INTERNAL_STAGE=1)", plan.target)
        return

    from build_system.stage import stage_artifacts_for_build

    target_layers = [plan.target]
    device = plan.device
    arch = None

    # Extract arch from docker_cmd if present. Multi-arch builds use a
    # compound platform like "linux/amd64,linux/arm64"; in that case pass
    # arch=None so staging prepares every arch (amd64/ and arm64/), matching
    # the dockerfile's per-${TARGETARCH} COPY/bind mount.
    for i, arg in enumerate(plan.docker_cmd):
        if arg == "--platform" and i + 1 < len(plan.docker_cmd):
            platform = plan.docker_cmd[i + 1]
            if "," in platform:
                arch = None
            elif "/" in platform:
                arch = platform.split("/")[1]
            break

    try:
        stage_root = stage_artifacts_for_build(
            target_layers=target_layers,
            device=device,
            arch=arch,
            project_root=context.project_root,
            clean_all=False,
        )
        logger.info("Staged artifacts for layer %s: %s", plan.target, stage_root)
    except Exception as e:
        logger.error("Failed to stage artifacts for layer %s: %s", plan.target, e)
        raise
