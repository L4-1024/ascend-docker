#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试依赖管理
"""
import os
import sys
import unittest

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from build_system.core.context import BuildContext
from build_system.planning.dependencies import (
    get_device_variant_indices,
    get_npu_targets,
    get_public_target_indices,
    get_public_targets,
    get_release_indices,
    has_device_variant,
)

class TestDependencyManager(unittest.TestCase):
    """测试依赖管理"""
    
    def setUp(self):
        """设置测试环境"""
        self.context = BuildContext(PROJECT_ROOT)
    
    def test_has_device_variant(self):
        """测试检查设备变体标记"""
        device_variant_indices = set(get_device_variant_indices(self.context))
        for index in get_npu_targets(self.context):
            self.assertEqual(has_device_variant(self.context, index), index in device_variant_indices)
        
        # 测试不存在的配置
        self.assertFalse(has_device_variant(self.context, 999))

    def test_config_derived_target_groups(self):
        """测试架构目标组由配置推导"""
        self.assertEqual(get_public_targets(self.context), ["gpu", "npu"])
        self.assertEqual(get_public_target_indices(self.context, "gpu"), ["1", "2", "3"])
        self.assertEqual(get_npu_targets(self.context), ["1", "2", "4", "5", "6", "7", "8", "9", "10"])
        self.assertEqual(get_device_variant_indices(self.context), ["8", "9", "10"])
        self.assertEqual(get_release_indices(self.context), ["10"])

if __name__ == "__main__":
    unittest.main()
