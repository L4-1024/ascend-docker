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
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))

from build_system.core.context import BuildContext
from build_system.execution.runner import build_single_image as run_single_image
from build_system.execution.runner import generate_build_report
from build_system.execution.release import dry_run_release_plan
from build_system.execution.release import publish_release_tags
from build_system.planning.dependencies import topological_sort_with_levels
from build_system.planning.image import extract_default_version
from build_system.planning.image import create_image_build_plan
from build_system.planning.image import MULTI_ARCH_PLATFORMS
from build_system.execution.multi_device import build_multi_device_parallel
from build_system.execution.parallel import build_parallel_with_dependencies
from build_system.artifacts.manager import prepare_build_dependencies
from build_system.artifacts.manager import build_source_wheel_artifacts
from build_system.artifacts.manager import DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE
from build_system.artifacts.manager import container_to_cpu_arch
from build_system.artifacts.manager import is_source_artifact_prepare_step
from build_system.artifacts.manager import resolve_env_var
from build_system.artifacts.manager import source_artifact_cache_reuse
from build_system.artifacts.manager import supported_cpu_arches
from build_system.artifacts.manager import DOWNLOAD_ARTIFACTS
from build_system.artifacts.manager import SOURCE_WHEEL_ARTIFACTS

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

BUILD_CONTEXT = BuildContext(PROJECT_ROOT)
_LAYER_DURATIONS: dict = {}
_LAYER_DURATIONS_LOCK = threading.Lock()


def source_artifact_arch_workers(arch_count):
    """Return bounded parallelism for source builds across architectures."""
    return max(1, min(arch_count, int(os.environ.get("SOURCE_ARTIFACT_ARCH_WORKERS", arch_count))))


def build_single_image(arg, arch=None, device="a2", force=False, prepare=True):
    """构建单个镜像并记录耗时供结构化报告使用。"""
    started = time.time()
    ok = run_single_image(BUILD_CONTEXT, str(arg), arch, device, force, prepare)
    elapsed = time.time() - started
    with _LAYER_DURATIONS_LOCK:
        _LAYER_DURATIONS[f"{arg}-{device}"] = elapsed
        _LAYER_DURATIONS[str(arg)] = elapsed
    return ok


def prepare_build_targets(args):
    """准备构建目标。"""
    if args.targets == ["release"]:
        return ["release"]
    build_targets = []
    for target in args.targets:
        if target in BUILD_CONTEXT.public_targets():
            build_targets.extend(BUILD_CONTEXT.public_target_indices(target))
        else:
            build_targets.append(target)
    return build_targets


def default_target_help() -> str:
    """返回面向 CLI 帮助的默认目标序列描述。"""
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
        default=["npu"],
        help=f"指定要构建的版本或公共目标，可一次指定多个，留空则默认构建 npu [{default_target_help()}] 序列",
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
        default=2,
        help="并行构建的最大工作线程数，默认为2；全设备发布构建建议设置为4",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只输出构建计划和本地依赖准备项，不下载依赖且不执行 docker build",
    )
    parser.add_argument(
        "--list-images",
        "--list",
        action="store_true",
        dest="list_images",
        help="只列出本次会产出的镜像清单（不构建）；搭配 --exists 标注已存在状态",
    )
    parser.add_argument(
        "--exists",
        action="store_true",
        help="--list-images 时额外检查每个镜像是否已存在（multi 走仓库 manifest，单架构走本地 docker）",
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


def _image_exists_status(dest_image, arch):
    """Return yes/partial(...)/no for whether an image already exists.

    multi-arch (arch is None, --push): 仓库 manifest（docker buildx imagetools inspect）。
    单架构 (arch given, --load): 本地 docker image inspect。
    """
    if arch is None:
        result = subprocess.run(
            ["docker", "buildx", "imagetools", "inspect", dest_image],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            return "no"
        present = [p for p in MULTI_ARCH_PLATFORMS if p in result.stdout]
        if len(present) == len(MULTI_ARCH_PLATFORMS):
            return "yes"
        if present:
            return "partial(" + ",".join(p.split("/")[-1] for p in present) + ")"
        return "no"
    result = subprocess.run(
        ["docker", "image", "inspect", dest_image],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return "yes" if result.returncode == 0 else "no"


def _device_scope(context, target, device):
    """Derive the scope label for a layer: common / gpu / npu / <device>.

    common — type=common，GPU/NPU 共用基础层
    gpu    — type=gpu，GPU 专属层
    npu    — type=npu 且非设备分叉，NPU 各型号共用层
    a2/a3/a5 — type=npu 且 device_variant，按具体 NPU 型号分叉
    """
    cfg = context.get_config(target)
    if cfg.get("device_variant", False):
        return device
    layer_type = cfg.get("type", "common")
    if layer_type == "gpu":
        return "gpu"
    if layer_type == "npu":
        return "npu"
    return "common"


def list_images_manifest(targets, arch, devices, exists=False):
    """打印本次会产出的镜像清单（target/scope/arch/dest_image，可选 exists）。

    按 dest_image 去重：非设备分叉层在多设备下 dest_image 相同，只列一行。
    scope 列按 type×device_variant 推导，区分 common/gpu/npu/具体型号。
    """
    rows = []
    seen = set()
    for device in devices:
        for target in targets:
            plan = create_image_build_plan(BUILD_CONTEXT, target, arch, device)
            if plan.dest_image in seen:
                continue
            seen.add(plan.dest_image)
            rows.append(
                {
                    "target": str(target),
                    "scope": _device_scope(BUILD_CONTEXT, target, device),
                    "arch": arch or "multi",
                    "dest_image": plan.dest_image,
                    "exists": _image_exists_status(plan.dest_image, arch) if exists else "",
                }
            )

    if not rows:
        logger.info("没有匹配的镜像产物")
        return

    headers = ["TARGET", "SCOPE", "ARCH"]
    if exists:
        headers.append("EXISTS")
    headers.append("DEST_IMAGE")
    keys = ["target", "scope", "arch"] + (["exists"] if exists else []) + ["dest_image"]
    widths = [max(len(h), max((len(r[k]) for r in rows), default=0)) for h, k in zip(headers, keys)]

    def fmt(row):
        return "  ".join(str(row[k]).ljust(widths[i]) for i, k in enumerate(keys))

    print("  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)))
    print("  ".join("-" * widths[i] for i in range(len(headers))))
    for row in rows:
        print(fmt(row))


def source_artifact_arches(arch):
    """Return cpu arches that need source artifact prebuilds for a build task."""
    if arch is None:
        return supported_cpu_arches()
    return [container_to_cpu_arch(arch)]


def artifact_arches_for_cache_reuse(cache_reuse, arch):
    """Return CPU arches for one artifact cache-reuse mode, avoiding duplicate project-bound work."""
    arches = source_artifact_arches(arch)
    if cache_reuse == "project_bound":
        return [arches[0]]
    return arches


def prepare_artifact_cache_reuse(step):
    """Return artifact cache cache_reuse for a direct-download or source-built prepare step."""
    if step in SOURCE_WHEEL_ARTIFACTS:
        return source_artifact_cache_reuse(step)
    return DOWNLOAD_ARTIFACTS.get(step, {}).get("cache_reuse", "arch_bound")


def artifact_prepare_devices(cache_reuse, devices):
    """Return devices needed for one artifact cache-reuse mode."""
    return devices if cache_reuse == "device_bound" else ["common"]


def artifact_prepare_tasks(context, targets, arch, devices):
    """Collect deduplicated host-cache prepare tasks for the requested targets."""
    tasks = []
    seen = set()
    for target in targets:
        prepare_steps = context.prepare_steps(target)
        if not prepare_steps:
            continue
        for step in prepare_steps:
            cache_reuse = prepare_artifact_cache_reuse(step)
            arches = artifact_arches_for_cache_reuse(cache_reuse, arch)
            task_devices = artifact_prepare_devices(cache_reuse, devices)
            if arch is None:
                task_iter = (
                    (cpu_arch, task_device)
                    for task_device in task_devices
                    for cpu_arch in arches
                )
            else:
                task_iter = (
                    (cpu_arch, task_device)
                    for cpu_arch in arches
                    for task_device in task_devices
                )
            for cpu_arch, task_device in task_iter:
                key = (cpu_arch, step, task_device)
                if key in seen:
                    continue
                seen.add(key)
                tasks.append(
                    {
                        "target": str(target),
                        "device": task_device,
                        "cache_reuse": cache_reuse,
                        "cpu_arch": cpu_arch,
                        "steps": [step],
                    }
                )
    return tasks


def source_artifact_prepare_tasks(context, targets, arch, devices):
    """Collect deduplicated source artifact prepare tasks for the requested targets."""
    return [
        task for task in artifact_prepare_tasks(context, targets, arch, devices)
        if is_source_artifact_prepare_step(task["steps"][0])
    ]


def source_artifact_base_image(context=None, target=None, device="common", step=None):
    """Return the fixed source artifact build environment image."""
    del context, target, device, step
    return resolve_env_var(os.environ.get("SOURCE_ARTIFACT_BASE_IMAGE", DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE))


def source_artifact_environment(context, target, device="common", step=None):
    """Return source artifact build args independent of NPU device variants."""
    build_device = device if device != "common" else context.enabled_devices()[0]
    build_args = context.build_arg_chain(target)
    values = {
        "SOURCE_ARTIFACT_BASE_IMAGE": source_artifact_base_image(context, target, device, step),
        "DEVICE": device,
    }
    for key, value in build_args.items():
        resolved_value = resolve_env_var(value)
        values[key] = resolved_value or extract_default_version(context.software_data, key)
    return values


@contextmanager
def source_artifact_env(context, target, device="common", step=None):
    """Expose generic source artifact build context for pre-build artifact warmup."""
    values = source_artifact_environment(context, target, device, step)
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


def prepare_artifacts(context, tasks, arch):
    """Prepare already-deduplicated host-cache artifacts."""
    if not tasks:
        logger.info("没有需要预构建的本地缓存产物")
        return

    grouped_tasks = {}
    for task in tasks:
        prepare_device = task["device"] if task["device"] != "common" else "a2"
        source_task = all(is_source_artifact_prepare_step(step) for step in task["steps"])
        if source_task:
            key = (task["target"], "source_wheel", prepare_device)
        else:
            key = (task["target"], task["steps"][0], prepare_device if arch is None else task["cpu_arch"])
        grouped = grouped_tasks.setdefault(
            key,
            {
                "target": task["target"],
                "device": prepare_device,
                "arch_steps": [],
                "steps": [],
            },
        )
        for step in task["steps"]:
            if step not in grouped["steps"]:
                grouped["steps"].append(step)
        grouped["arch_steps"].append((task["cpu_arch"], tuple(task["steps"])))

    logger.info("开始统一预构建本地缓存产物，共 %s 个任务", sum(len(task["arch_steps"]) for task in grouped_tasks.values()))
    for task in grouped_tasks.values():
        with source_artifact_env(context, task["target"], task["device"]):
            if all(all(is_source_artifact_prepare_step(step) for step in steps) for _, steps in task["arch_steps"]):
                by_arch = {}
                for cpu_arch, steps in task["arch_steps"]:
                    by_arch.setdefault(cpu_arch, []).extend(steps)

                def run_source_build(cpu_arch, steps):
                    logger.info(
                        "预构建源码缓存产物: target=%s arch=%s device=%s steps=%s",
                        task["target"],
                        cpu_arch,
                        task["device"],
                        ",".join(steps),
                    )
                    build_source_wheel_artifacts(steps, cpu_arch, task["device"])

                if len(by_arch) == 1:
                    for cpu_arch, steps in by_arch.items():
                        run_source_build(cpu_arch, steps)
                    continue

                workers = source_artifact_arch_workers(len(by_arch))
                batch_plan = "; ".join(
                    f"{cpu_arch}=[{','.join(steps)}]"
                    for cpu_arch, steps in by_arch.items()
                )
                logger.info(
                    "并发预构建源码缓存产物: target=%s device=%s workers=%s plan=%s",
                    task["target"],
                    task["device"],
                    workers,
                    batch_plan,
                )
                with ThreadPoolExecutor(max_workers=workers) as executor:
                    futures = [
                        executor.submit(run_source_build, cpu_arch, steps)
                        for cpu_arch, steps in by_arch.items()
                    ]
                    for future in as_completed(futures):
                        future.result()
                continue

            for cpu_arch, steps in task["arch_steps"]:
                logger.info(
                    "预构建缓存产物: target=%s arch=%s device=%s steps=%s",
                    task["target"],
                    cpu_arch,
                    task["device"],
                    ",".join(steps),
                )
                prepare_build_dependencies(
                    int(task["target"]),
                    cpu_arch,
                    task["device"],
                    steps=list(steps),
                )


def prepare_source_artifacts(context, targets, arch, devices):
    """Build source wheel artifacts once when their reusable base image is already available."""
    prepare_artifacts(context, source_artifact_prepare_tasks(context, targets, arch, devices), arch)


def make_source_artifact_preparer(context):
    """Create a once-only hook used by build schedulers before source-consuming layers."""
    prepared = set()

    def before_level(targets, arch, devices):
        tasks = artifact_prepare_tasks(context, targets, arch, devices)
        pending = []
        for task in tasks:
            key = (task["cpu_arch"], task["steps"][0], task["device"])
            if key in prepared:
                continue
            prepared.add(key)
            pending.append(task)
        if pending:
            prepare_artifacts(context, pending, arch)

    return before_level


def run_serial_build(targets, arch, devices, force=False):
    """Run serial builds while preparing source artifacts after their base layers are ready."""
    before_level = make_source_artifact_preparer(BUILD_CONTEXT)
    results = {}
    for device in devices:
        logger.info("开始构建 %s 设备类型的镜像", device)
        for level_targets in topological_sort_with_levels(targets, BUILD_CONTEXT):
            before_level(level_targets, arch, [device])
            for target in level_targets:
                ok = build_single_image(target, arch, device, force, prepare=False)
                results[f"{target}-{device}"] = ok
                if not ok:
                    return results
    return results


def main():
    """主函数。"""
    args = parse_args()
    if "release" in args.targets and args.targets != ["release"]:
        raise SystemExit("release 是独立发布目标，不能和普通构建目标混用")

    devices = [args.device] if args.device != "all" else BUILD_CONTEXT.enabled_devices()
    if args.targets == ["release"]:
        if args.list_images:
            raise SystemExit("--list-images 不支持 release 目标")
        if args.dry_run:
            print(json.dumps(dry_run_release_plan(BUILD_CONTEXT, devices, args.arch), ensure_ascii=False, indent=2))
            return
        if not publish_release_tags(BUILD_CONTEXT, devices, args.arch):
            sys.exit(1)
        return

    build_targets = prepare_build_targets(args)

    if args.list_images:
        logging.getLogger("build_system").setLevel(logging.WARNING)
        list_images_manifest(build_targets, args.arch, devices, exists=args.exists)
        return

    if args.dry_run:
        logging.getLogger("build_system").setLevel(logging.WARNING)
        print(json.dumps(dry_run_plan(build_targets, args.arch, devices), ensure_ascii=False, indent=2))
        return

    # Docker build (Phase 3 — cache and stage are handled by build.sh)
    logger.info("=" * 60)
    logger.info("Building Docker images")
    logger.info("=" * 60)
    source_artifact_preparer = make_source_artifact_preparer(BUILD_CONTEXT)

    with _LAYER_DURATIONS_LOCK:
        _LAYER_DURATIONS.clear()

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
        report_path = generate_build_report(
            BUILD_CONTEXT, results, build_targets, devices, args.arch or "", dict(_LAYER_DURATIONS)
        )
        logger.info("结构化构建报告已写入: %s (最新: logs/build-report-latest.json)", report_path)
        if not results or not all(results.values()):
            sys.exit(1)
        return

    all_results = {}
    failed = False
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
            all_results.update({f"{k}-{device}": v for k, v in results.items()})
            if not results or not all(results.values()):
                failed = True
                break
        else:
            results = run_serial_build(build_targets, args.arch, [device], args.force)
            all_results.update(results)
            if not results or not all(results.values()):
                failed = True
                break

    if all_results:
        report_path = generate_build_report(
            BUILD_CONTEXT, all_results, build_targets, devices, args.arch or "", dict(_LAYER_DURATIONS)
        )
        logger.info("结构化构建报告已写入: %s (最新: logs/build-report-latest.json)", report_path)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
