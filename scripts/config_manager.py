#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
配置管理模块
负责配置文件的加载、环境变量替换、验证和管理
"""
import os
import json
import re
from typing import Dict, List, Any, Optional

class ConfigManager:
    """配置管理类"""
    
    def __init__(self, project_root: str):
        """初始化配置管理器"""
        self.project_root = project_root
        self.config_path = os.path.join(project_root, "config", "config.json")
        self.software_path = os.path.join(project_root, "config", "software.json")
        self.config_data = {}
        self.software_data = {}
        self.load_configs()
    
    def load_configs(self):
        """加载配置文件"""
        self.config_data = self._load_json(self.config_path)
        self.software_data = self._load_json(self.software_path)
    
    def _load_json(self, file_path: str) -> Dict:
        """加载JSON文件并支持环境变量替换"""
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # 替换环境变量 ${VAR} 或 $VAR
        content = self._replace_env_variables(content)
        
        return json.loads(content)
    
    def _replace_env_variables(self, content: str) -> str:
        """替换字符串中的环境变量"""
        # 匹配 ${VAR:-default} 格式
        pattern = r'\$\{([^:-]+)(?::-([^}]+))?\}'
        def replace_var(match):
            var_name = match.group(1)
            default_value = match.group(2) if match.group(2) else match.group(0)
            return os.environ.get(var_name, default_value)
        
        content = re.sub(pattern, replace_var, content)
        
        # 匹配 $VAR 格式
        pattern = r'\$(\w+)'
        def replace_var_simple(match):
            var_name = match.group(1)
            return os.environ.get(var_name, match.group(0))
        
        content = re.sub(pattern, replace_var_simple, content)
        
        return content
    
    def get_config(self, index: str or int) -> Dict:
        """获取指定索引的配置"""
        if index == "test":
            return next((item for item in self.config_data if item.get("index") == "test"), {})
        
        index = int(index)
        return next((item for item in self.config_data if item.get("index") == index), {})
    
    def get_software_info(self, software: str) -> Dict:
        """获取软件信息"""
        return self.software_data.get(software, {})
    
    def get_global_tag(self) -> str:
        """获取全局标签"""
        return self.software_data.get("global_tag", {}).get("version", "test")
    
    def validate_config(self) -> bool:
        """验证配置的正确性"""
        try:
            # 验证config.json
            assert isinstance(self.config_data, list), "config.json 必须是列表格式"
            
            for item in self.config_data:
                assert isinstance(item, dict), "配置项必须是字典格式"
                assert "index" in item, "配置项缺少index字段"
                assert "name" in item, "配置项缺少name字段"
                assert "softwares" in item, "配置项缺少softwares字段"
                assert isinstance(item["softwares"], list), "softwares必须是列表格式"
                
                # 验证base配置
                if "base" in item:
                    assert isinstance(item["base"], dict), "base必须是字典格式"
                    assert "index" in item["base"], "base缺少index字段"
            
            # 验证software.json
            assert isinstance(self.software_data, dict), "software.json 必须是字典格式"
            assert "global_tag" in self.software_data, "software.json 缺少global_tag字段"
            
            return True
        except Exception as e:
            print(f"配置验证失败: {str(e)}")
            return False
    
    def get_dependency_order(self) -> List[int]:
        """获取构建依赖顺序"""
        # 构建依赖图
        dependency_map = {}
        for item in self.config_data:
            index = item.get("index")
            if isinstance(index, int):
                base_index = item.get("base", {}).get("index")
                if base_index and isinstance(base_index, int):
                    dependency_map[index] = base_index
        
        # 拓扑排序
        visited = set()
        result = []
        
        def dfs(node):
            if node in visited:
                return
            visited.add(node)
            if node in dependency_map:
                dfs(dependency_map[node])
            result.append(node)
        
        for node in [item.get("index") for item in self.config_data if isinstance(item.get("index"), int)]:
            if node not in visited:
                dfs(node)
        
        return result
    
    def update_config(self, config_updates: Dict):
        """更新配置"""
        # 这里可以实现配置的动态更新
        pass
    
    def get_device_specific_config(self, device: str, index: int) -> Dict:
        """获取设备特定的配置"""
        # 深拷贝配置，避免修改原始配置
        import copy
        config = copy.deepcopy(self.get_config(index))
        # 替换device_place
        if "softwares" in config:
            config["softwares"] = [device if item == "device_place" else item for item in config["softwares"]]
        config["device"] = device
        return config
