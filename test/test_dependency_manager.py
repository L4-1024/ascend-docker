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

from dependency_manager import set_project_root, has_device_place

class TestDependencyManager(unittest.TestCase):
    """测试依赖管理"""
    
    def setUp(self):
        """设置测试环境"""
        set_project_root(PROJECT_ROOT)
    
    def test_has_device_place(self):
        """测试检查设备占位符"""
        # 测试不包含 device_place 的配置
        self.assertFalse(has_device_place(1))
        self.assertFalse(has_device_place(2))
        
        # 测试包含 device_place 的配置
        self.assertTrue(has_device_place(4))
        self.assertTrue(has_device_place(5))
        self.assertTrue(has_device_place(6))
        
        # 测试 test 配置
        self.assertFalse(has_device_place("test"))
        
        # 测试不存在的配置
        self.assertFalse(has_device_place(999))

if __name__ == "__main__":
    unittest.main()
