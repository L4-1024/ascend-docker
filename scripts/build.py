#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Docker 镜像构建入口。

CLI 只负责参数解析和构建策略选择；配置、镜像规划和命令执行分别由下层模块处理。
"""
import argparse
import logging
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from build_context import BuildContext
from build_runner import build_single_image as run_single_image
from build_runner import write_ascend_install_md as runner_write_ascend_install_md
from dependency_manager import set_project_root, has_device_variant, get_build_dependencies
from image_planner import (
    COMMON_SYSTEM_PARAM,
    SYSTEM_PARAM_WITH_ARCH,
    SYSTEM_PARAM_WITH_DOUBLE_ARCH,
    extract_default_version as planner_extract_default_version,
    get_base_image as planner_get_base_image,
    get_build_args as planner_get_build_args,
)
from multi_device_builder import build_multi_device_parallel
from parallel_builder import build_parallel_with_dependencies
from tools import resolve_env_var

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

set_project_root(PROJECT_ROOT)
BUILD_CONTEXT = BuildContext(PROJECT_ROOT)
GLOBAL_TAG = BUILD_CONTEXT.global_tag


def get_build_params(index, device):
    """获取构建参数。"""
    return BUILD_CONTEXT.get_device_build_params(index, device)


def get_base_image(index, device):
    """获取基础镜像。"""
    return planner_get_base_image(BUILD_CONTEXT, index, device)


def extract_default_version(software_info, key):
    """从 software.json 中提取默认版本值。"""
    return planner_extract_default_version(software_info, key)


def get_build_args(key_value):
    """获取 docker build-arg 参数。"""
    return planner_get_build_args(BUILD_CONTEXT, key_value)


def write_ascend_install_md(dest_image, build_params):
    """生成 ascend_install.md 文件，记录镜像信息及软件清单。"""
    return runner_write_ascend_install_md(BUILD_CONTEXT, dest_image, build_params)


def build_single_image(arg, arch=None, device="a2"):
    """构建单个镜像。"""
    return run_single_image(BUILD_CONTEXT, str(arg), arch, device)


def prepare_build_targets(args):
    """准备构建目标。"""
    build_targets = []
    for target in args.targets:
        if target == "npu":
            build_targets.extend(["1", "2", "4", "5", "6", "7", "8"])
        else:
            build_targets.append(target)
    return build_targets


def parse_args():
    """解析 CLI 参数。"""
    parser = argparse.ArgumentParser(
        description="Docker 镜像批量构建脚本",
        add_help=False,
    )
    parser.add_argument(
        "targets",
        nargs="*",
        choices=["1", "2", "3", "4", "5", "6", "7", "8", "npu"],
        help="指定要构建的版本，可一次指定多个，留空则默认构建 npu [1,2,4,5,6,7,8] 序列",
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
        choices=["a2", "a3", "a5", "all"],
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
        help="并行构建的最大工作线程数，默认为2",
    )
    parser.add_argument(
        "-h",
        "--help",
        action="help",
        help="显示帮助信息并退出",
    )
    return parser.parse_args()


def main():
    """主函数。"""
    args = parse_args()
    if not args.targets:
        args.targets = ["npu"]

    devices = [args.device] if args.device != "all" else ["a2", "a3", "a5"]
    build_targets = prepare_build_targets(args)

    if args.device == "all" and args.parallel:
        logger.info("使用多设备并发构建模式，设备类型: %s，最大工作线程数: %s", devices, args.workers)
        results = build_multi_device_parallel(build_targets, args.arch, devices, args.workers, build_single_image)
        if not results or not all(results.values()):
            sys.exit(1)
        return

    for device in devices:
        logger.info("开始构建 %s 设备类型的镜像", device)
        if args.parallel:
            logger.info("使用并行构建模式，最大工作线程数: %s", args.workers)
            results = build_parallel_with_dependencies(build_targets, args.arch, device, args.workers, build_single_image)
            if not results or not all(results.values()):
                sys.exit(1)
        else:
            for target in build_targets:
                if not build_single_image(target, args.arch, device):
                    sys.exit(1)


if __name__ == "__main__":
    main()
