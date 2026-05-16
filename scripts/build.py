#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Docker 镜像构建入口。

CLI 只负责参数解析和构建策略选择；配置、镜像规划和命令执行分别由下层模块处理。
"""
import argparse
import json
import logging
import os
import sys
from contextlib import contextmanager

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from build_context import BuildContext
from build_runner import build_single_image as run_single_image
from dependency_manager import set_project_root
from dependency_manager import topological_sort_with_levels
from image_planner import extract_default_version
from image_planner import create_image_build_plan
from image_planner import get_base_image
from multi_device_builder import build_multi_device_parallel
from parallel_builder import build_parallel_with_dependencies
from tools import container_to_cpu_arch
from tools import is_source_artifact_prepare_step
from tools import prepare_build_dependencies
from tools import resolve_env_var
from tools import SOURCE_WHEEL_ARTIFACTS
from tools import supported_cpu_arches

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

set_project_root(PROJECT_ROOT)
BUILD_CONTEXT = BuildContext(PROJECT_ROOT)


def build_single_image(arg, arch=None, device="a2", force=False):
    """构建单个镜像。"""
    return run_single_image(BUILD_CONTEXT, str(arg), arch, device, force)


def prepare_build_targets(args):
    """准备构建目标。"""
    build_targets = []
    for target in args.targets:
        if target == "npu":
            build_targets.extend(BUILD_CONTEXT.npu_targets())
        else:
            build_targets.append(target)
    return build_targets


def npu_target_help() -> str:
    """返回面向 CLI 帮助的 NPU 目标序列描述。"""
    return ",".join(BUILD_CONTEXT.npu_targets())


def parse_args():
    """解析 CLI 参数。"""
    parser = argparse.ArgumentParser(
        description="Docker 镜像批量构建脚本",
        add_help=False,
    )
    parser.add_argument(
        "targets",
        nargs="*",
        choices=BUILD_CONTEXT.target_choices(),
        help=f"指定要构建的版本，可一次指定多个，留空则默认构建 npu [{npu_target_help()}] 序列",
    )
    parser.add_argument(
        "-a",
        "--arch",
        choices=["amd64", "arm64"],
        default=None,
        help="指定构建的目标架构，若不指定则使用默认多架构配置,并且推送SWR仓库; 开发环境选择amd64或者arm64",
    )
    parser.add_argument(
        "-d",
        "--device",
        choices=BUILD_CONTEXT.device_choices(),
        default="all",
        help="指定设备类型，默认为 all（同时构建 a2、a3 和 a5），特殊情况可指定单个设备类型",
    )
    parser.add_argument(
        "-p",
        "--parallel",
        action="store_true",
        default=True,
        help="启用并行构建模式（默认启用），使用 --no-parallel 禁用",
    )
    parser.add_argument(
        "--no-parallel",
        action="store_false",
        dest="parallel",
        help="禁用并行构建模式，使用串行构建",
    )
    parser.add_argument(
        "-w",
        "--workers",
        type=int,
        default=1,
        help="并行构建的最大工作线程数，默认为1",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只输出构建计划和本地依赖准备项，不下载依赖且不执行 docker build",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="即使目标镜像已存在也强制重新构建",
    )
    parser.add_argument(
        "-h",
        "--help",
        action="help",
        help="显示帮助信息并退出",
    )
    return parser.parse_args()


def dry_run_plan(targets, arch, devices):
    """生成可审查的构建计划，不执行下载或 docker build。"""
    plans = []
    for device in devices:
        for target in targets:
            plan = create_image_build_plan(BUILD_CONTEXT, target, arch, device)
            plans.append(
                {
                    "target": target,
                    "device": device,
                    "device_variant": BUILD_CONTEXT.has_device_variant(target),
                    "prepare": BUILD_CONTEXT.prepare_steps(target),
                    "dockerfile": os.path.relpath(plan.dockerfile, PROJECT_ROOT),
                    "dest_image": plan.dest_image,
                    "log_filename": plan.log_filename,
                    "docker_cmd": plan.docker_cmd,
                }
            )
    return {
        "targets": targets,
        "arch": arch or "multi",
        "devices": devices,
        "common_targets": [
            target for target in targets
            if not BUILD_CONTEXT.has_device_variant(target)
        ],
        "device_variant_targets": [
            target for target in targets
            if BUILD_CONTEXT.has_device_variant(target)
        ],
        "plans": plans,
    }


def source_artifact_arches(arch):
    """Return cpu arches that need source artifact prebuilds for a build task."""
    if arch is None:
        return supported_cpu_arches()
    return [container_to_cpu_arch(arch)]


def source_artifact_prepare_tasks(context, targets, arch, devices):
    """Collect deduplicated source artifact prepare tasks for the requested targets."""
    tasks = []
    seen = set()
    del devices
    for target in targets:
        source_steps = [
            step for step in context.prepare_steps(target)
            if is_source_artifact_prepare_step(step)
        ]
        if not source_steps:
            continue
        for cpu_arch in source_artifact_arches(arch):
            for step in source_steps:
                key = (cpu_arch, step)
                if key in seen:
                    continue
                seen.add(key)
                tasks.append(
                    {
                        "target": str(target),
                        "device": "common",
                        "cpu_arch": cpu_arch,
                        "steps": [step],
                    }
                )
    return tasks


def source_artifact_base_image(context, target):
    """Return the nearest reusable non-device base image for source artifact builds."""
    base = context.get_config(target).get("base", {})
    base_index = base.get("index")
    if base_index is None:
        return get_base_image(context, target, context.enabled_devices()[0])
    while context.has_device_variant(base_index):
        base = context.get_config(base_index).get("base", {})
        base_index = base.get("index")
        if base_index is None:
            return get_base_image(context, target, context.enabled_devices()[0])
    return create_image_build_plan(
        context,
        str(base_index),
        arch=None,
        device=context.enabled_devices()[0],
    ).dest_image


def source_artifact_install_cann(context, target):
    """Return whether the artifact builder base still needs CANN installed."""
    base = context.get_config(target).get("base", {})
    base_index = base.get("index")
    if base_index is None:
        return "1"
    while context.has_device_variant(base_index):
        base = context.get_config(base_index).get("base", {})
        base_index = base.get("index")
        if base_index is None:
            return "1"
    base_softwares = context.get_config(base_index).get("softwares", [])
    return "0" if "cann" in base_softwares else "1"


def source_artifact_environment(context, target):
    """Return source artifact build args independent of NPU device variants."""
    build_params = context.get_device_build_params(target, context.enabled_devices()[0])
    values = {
        "SOURCE_ARTIFACT_BASE_IMAGE": source_artifact_base_image(context, target),
        "DEVICE": "common",
        "INSTALL_CANN": source_artifact_install_cann(context, target),
        "MAMBA_ENV": resolve_env_var(build_params.get("arg", {}).get("MAMBA_ENV", "")) or "ascend-torch",
    }
    for key, value in build_params.get("arg", {}).items():
        resolved_value = resolve_env_var(value)
        values[key] = resolved_value or extract_default_version(context.software_data, key)
    values.setdefault("CANN_VERSION", resolve_env_var(context.software_version("cann")))
    values.setdefault("PYTHON_VERSION", resolve_env_var(context.software_version("python")))
    values.setdefault("TORCH_VERSION", resolve_env_var(context.software_version("torch")))
    return values


@contextmanager
def source_artifact_env(context, target):
    """Expose generic source artifact build context for pre-build artifact warmup."""
    values = source_artifact_environment(context, target)
    previous = {key: os.environ.get(key) for key in values}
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


def prepare_source_artifacts(context, targets, arch, devices):
    """Build source wheel artifacts once when their reusable base image is already available."""
    tasks = source_artifact_prepare_tasks(context, targets, arch, devices)
    if not tasks:
        logger.info("没有需要预构建的源码 wheel 产物")
        return

    cann_version = resolve_env_var(context.software_version("cann"))
    needs_cann_files = any(
        SOURCE_WHEEL_ARTIFACTS[task["steps"][0]].get("install_cann", "1") == "1"
        and source_artifact_install_cann(context, task["target"]) == "1"
        for task in tasks
    )
    needs_torch_npu = any(task["steps"][0] in ("torchvision_npu", "sgl_kernel_npu") for task in tasks)
    setup_steps = []
    if needs_cann_files:
        setup_steps.append("cann_common")
    if needs_torch_npu:
        setup_steps.append("torch_npu")
    if setup_steps:
        logger.info("准备源码 wheel 构建器所需的离线依赖")
        prepare_build_dependencies(
            4,
            arch,
            setup_steps,
            cann_version,
            "a2",
            include_source_artifacts=False,
        )
    logger.info("开始统一预构建源码 wheel 产物，共 %s 组任务", len(tasks))
    for task in tasks:
        logger.info(
            "预构建源码 wheel: target=%s scope=%s arch=%s steps=%s",
            task["target"],
            task["device"],
            task["cpu_arch"],
            ",".join(task["steps"]),
        )
        with source_artifact_env(context, task["target"]):
            prepare_build_dependencies(
                int(task["target"]),
                task["cpu_arch"],
                task["steps"],
                cann_version,
                "a2",
                include_source_artifacts=True,
            )


def make_source_artifact_preparer(context):
    """Create a once-only hook used by build schedulers before source-consuming layers."""
    prepared = set()

    def before_level(targets, arch, devices):
        tasks = source_artifact_prepare_tasks(context, targets, arch, devices)
        pending = []
        for task in tasks:
            key = (task["cpu_arch"], task["steps"][0])
            if key in prepared:
                continue
            prepared.add(key)
            pending.append(task["target"])
        if pending:
            prepare_source_artifacts(context, pending, arch, devices)

    return before_level


def run_serial_build(targets, arch, devices, force=False):
    """Run serial builds while preparing source artifacts after their base layers are ready."""
    before_level = make_source_artifact_preparer(BUILD_CONTEXT)
    for device in devices:
        logger.info("开始构建 %s 设备类型的镜像", device)
        for level_targets in topological_sort_with_levels(targets, BUILD_CONTEXT):
            before_level(level_targets, arch, [device])
            for target in level_targets:
                if not build_single_image(target, arch, device, force):
                    sys.exit(1)


def main():
    """主函数。"""
    args = parse_args()
    if not args.targets:
        args.targets = ["npu"]

    devices = [args.device] if args.device != "all" else BUILD_CONTEXT.enabled_devices()
    build_targets = prepare_build_targets(args)

    if args.dry_run:
        print(json.dumps(dry_run_plan(build_targets, args.arch, devices), ensure_ascii=False, indent=2))
        return

    source_artifact_preparer = make_source_artifact_preparer(BUILD_CONTEXT)

    if args.device == "all" and args.parallel:
        logger.info("使用多设备并发构建模式，设备类型: %s，最大工作线程数: %s", devices, args.workers)
        results = build_multi_device_parallel(
            build_targets,
            args.arch,
            devices,
            args.workers,
            build_single_image,
            BUILD_CONTEXT,
            args.force,
            source_artifact_preparer,
        )
        if not results or not all(results.values()):
            sys.exit(1)
        return

    for device in devices:
        logger.info("开始构建 %s 设备类型的镜像", device)
        if args.parallel:
            logger.info("使用并行构建模式，最大工作线程数: %s", args.workers)
            results = build_parallel_with_dependencies(
                build_targets,
                args.arch,
                device,
                args.workers,
                build_single_image,
                BUILD_CONTEXT,
                args.force,
                source_artifact_preparer,
            )
            if not results or not all(results.values()):
                sys.exit(1)
        else:
            run_serial_build(build_targets, args.arch, [device], args.force)


if __name__ == "__main__":
    main()
