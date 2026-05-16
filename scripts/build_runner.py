#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
构建执行层。

负责构建前准备、元信息输出、Docker 命令执行和日志落盘。
"""
import logging
import os
import subprocess
import time
from typing import Any, Dict

from build_context import BuildContext
from image_planner import ImageBuildPlan, create_image_build_plan
from tools import prepare_build_dependencies, resolve_env_var

logger = logging.getLogger(__name__)


def write_ascend_install_md(
    context: BuildContext,
    dest_image: str,
    build_params: Dict[str, Any],
) -> None:
    """生成 ascend_install.md 文件，记录镜像信息及软件清单。"""
    os.makedirs(context.tmp_dir, exist_ok=True)
    md_path = os.path.join(context.tmp_dir, "ascend_install.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("**一键获取镜像**\n\n")
        f.write(f"```docker pull {dest_image}```\n\n")
        f.write(f"**构建时间:** {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime())}\n\n")
        f.write("## 软件信息\n")
        f.write("| 软件名称 | 版本 | 备注 |\n")
        f.write("|----------|------|------|\n")
        for software in build_params.get("softwares", []):
            if software in context.software_data:
                version = context.software_version(software) or "-"
                description = context.software_description(software)
                f.write(f"| {software} | {version} | {description} |\n")

    image_path = os.path.join(context.tmp_dir, "image.info")
    with open(image_path, "w", encoding="utf-8") as f:
        f.write(f"{dest_image}\n")


def execute_build_plan(context: BuildContext, plan: ImageBuildPlan) -> bool:
    """执行单镜像构建计划。"""
    logger.info("开始构建镜像: %s，设备类型: %s", plan.dest_image, plan.device)
    write_ascend_install_md(context, plan.dest_image, plan.build_params)
    logger.info("\n执行命令: %s", " ".join(plan.docker_cmd))

    start_time = time.time()
    os.makedirs(context.logs_dir, exist_ok=True)
    log_path = os.path.join(context.logs_dir, plan.log_filename)

    try:
        with open(log_path, "a", encoding="utf-8") as log_file:
            result = subprocess.run(
                plan.docker_cmd,
                stdout=log_file,
                stderr=log_file,
                check=False,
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
) -> bool:
    """准备并构建单个镜像。"""
    cann_version = resolve_env_var(context.software_version("cann"))
    prepare_build_dependencies(int(target), arch, cann_version, device)
    plan = create_image_build_plan(context, target, arch, device)
    return execute_build_plan(context, plan)
