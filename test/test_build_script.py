#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试构建脚本
"""
import os
import sys
import unittest
from unittest.mock import patch

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts"))

from build import get_build_params, get_dest_image, get_base_image, prepare_build_targets
from build import parse_args
from build_context import BuildContext
from image_planner import create_image_build_plan

class TestBuildScript(unittest.TestCase):
    """测试构建脚本"""
    
    def test_prepare_build_targets(self):
        """测试准备构建目标"""
        # 测试空目标
        class Args:
            targets = []
        args = Args()
        build_targets = prepare_build_targets(args)
        self.assertEqual(build_targets, [])
        
        # 测试包含 npu 的目标
        class Args:
            targets = ["npu"]
        args = Args()
        build_targets = prepare_build_targets(args)
        self.assertEqual(build_targets, ["1", "2", "4", "5", "6", "7"])
        
        # 测试包含具体数字的目标
        class Args:
            targets = ["1", "2", "3"]
        args = Args()
        build_targets = prepare_build_targets(args)
        self.assertEqual(build_targets, ["1", "2", "3"])
        
        # 测试混合目标
        class Args:
            targets = ["npu", "test"]
        args = Args()
        build_targets = prepare_build_targets(args)
        self.assertEqual(build_targets, ["1", "2", "4", "5", "6", "7", "test"])

    def test_config_args_are_included_in_build_command(self):
        """测试 config.json 中声明的 arg 都会传入 docker buildx 命令"""
        context = BuildContext(PROJECT_ROOT)

        with patch("image_planner.prepare_dockerfile", return_value="/tmp/test.dockerfile"):
            for config in context.config_data:
                index = config.get("index")
                if index == "test":
                    continue

                expected_args = config.get("arg", {})
                plan = create_image_build_plan(context, index, arch="amd64", device="a2")
                build_arg_values = [
                    plan.docker_cmd[i + 1]
                    for i, item in enumerate(plan.docker_cmd[:-1])
                    if item == "--build-arg"
                ]

                for arg_name in expected_args:
                    self.assertTrue(
                        any(value.startswith(f"{arg_name}=") for value in build_arg_values),
                        f"index {index} 缺少 --build-arg {arg_name}",
                    )

    def test_a5_device_is_supported(self):
        """测试构建入口支持 a5 设备"""
        with patch.object(sys, "argv", ["build.py", "--device", "a5", "npu"]):
            args = parse_args()

        self.assertEqual(args.device, "a5")

if __name__ == "__main__":
    unittest.main()
