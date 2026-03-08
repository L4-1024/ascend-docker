#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试构建脚本
"""
import os
import sys
import unittest
from unittest.mock import patch, MagicMock

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts"))

from build import get_build_params, get_dest_image, get_base_image, prepare_build_targets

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

if __name__ == "__main__":
    unittest.main()
