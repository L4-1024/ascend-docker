#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试配置管理器
"""
import os
import sys
import unittest

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
scripts_path = os.path.join(PROJECT_ROOT, "scripts")
if scripts_path not in sys.path:
    sys.path.insert(0, scripts_path)

from config_manager import ConfigManager

class TestConfigManager(unittest.TestCase):
    """测试配置管理器"""
    
    def setUp(self):
        """设置测试环境"""
        self.config_manager = ConfigManager(PROJECT_ROOT)
    
    def test_load_configs(self):
        """测试加载配置文件"""
        self.assertIsInstance(self.config_manager.config_data, list)
        self.assertIsInstance(self.config_manager.software_data, dict)
    
    def test_get_config(self):
        """测试获取配置"""
        # 测试获取数字索引配置
        for index in self.config_manager.get_all_indices():
            config = self.config_manager.get_config(index)
            self.assertIsInstance(config, dict)
            self.assertEqual(config.get("index"), index)

    def test_target_groups_are_derived_from_config(self):
        """测试构建目标组从配置推导"""
        self.assertEqual(self.config_manager.valid_index_types, set(self.config_manager.get_all_indices()))
        self.assertEqual(self.config_manager.get_public_targets(), ["gpu", "npu"])
        self.assertEqual(self.config_manager.get_public_target_indices("gpu"), ["1", "2", "3"])
        self.assertEqual(self.config_manager.get_npu_targets(), ["1", "2", "4", "5", "6", "7", "8", "9"])
        self.assertEqual(self.config_manager.get_device_variant_indices(), ["4", "5", "6", "7", "8", "9"])
        self.assertEqual(self.config_manager.get_release_indices(), ["9"])
    
    def test_get_software_info(self):
        """测试获取软件信息"""
        # 测试获取存在的软件信息
        software_info = self.config_manager.get_software_info("python")
        self.assertIsInstance(software_info, dict)
        
        # 测试获取不存在的软件信息
        software_info = self.config_manager.get_software_info("non_existent_software")
        self.assertEqual(software_info, {})
    
    def test_get_global_tag(self):
        """测试获取全局标签"""
        global_tag = self.config_manager.get_global_tag()
        self.assertIsInstance(global_tag, str)
    
    def test_validate_configs(self):
        """测试验证配置"""
        result = self.config_manager.validate_configs()
        self.assertTrue(result)
    
    def test_get_dependency_order(self):
        """测试获取依赖顺序"""
        dependency_order = self.config_manager.get_dependency_order()
        self.assertIsInstance(dependency_order, list)
        self.assertTrue(len(dependency_order) > 0)
    
    def test_get_device_specific_config(self):
        """测试获取设备特定的配置"""
        # 测试获取 a2 设备的配置
        a2_config = self.config_manager.get_device_specific_config("a2", 4)
        self.assertIsInstance(a2_config, dict)
        self.assertEqual(a2_config.get("device_bound"), "a2")
        
        # 测试获取 a3 设备的配置
        a3_config = self.config_manager.get_device_specific_config("a3", 4)
        self.assertIsInstance(a3_config, dict)
        self.assertEqual(a3_config.get("device_bound"), "a3")

        # 测试获取 a5 设备的配置
        a5_config = self.config_manager.get_device_specific_config("a5", 4)
        self.assertIsInstance(a5_config, dict)
        self.assertEqual(a5_config.get("device_bound"), "a5")

if __name__ == "__main__":
    unittest.main()
