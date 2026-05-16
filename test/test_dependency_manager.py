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
sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts"))

from dependency_manager import set_project_root, has_device_variant, validate_target

class TestDependencyManager(unittest.TestCase):
    """测试依赖管理"""
    
    def setUp(self):
        """设置测试环境"""
        set_project_root(PROJECT_ROOT)
    
    def test_has_device_variant(self):
        """测试检查设备变体标记"""
        # 测试不包含 device_variant 的配置
        self.assertFalse(has_device_variant(1))
        self.assertFalse(has_device_variant(2))
        
        # 测试包含 device_variant 的配置
        self.assertTrue(has_device_variant(4))
        self.assertTrue(has_device_variant(5))
        self.assertTrue(has_device_variant(6))
        self.assertTrue(has_device_variant(7))
        self.assertTrue(has_device_variant(8))
        
        # 测试不存在的配置
        self.assertFalse(has_device_variant(999))

    def test_test_target_is_not_valid(self):
        """测试不再支持 test 构建目标"""
        self.assertFalse(validate_target("test"))

if __name__ == "__main__":
    unittest.main()
