#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
配置管理模块
负责配置文件的加载、环境变量替换、验证和管理
"""
import os
import json
import copy
import logging
from typing import Dict, List, Any, Optional, Union

logger = logging.getLogger(__name__)

class ConfigValidationError(Exception):
    """配置验证异常"""
    pass

class ConfigManager:
    """配置管理类"""
    
    VALID_DEVICE_TYPES = {"a2", "a3", "a5"}
    VALID_INDEX_TYPES = {1, 2, 3, 4, 5, 6, 7, "test"}
    
    def __init__(self, project_root: str, validate: bool = True):
        """初始化配置管理器"""
        self.project_root = project_root
        self.config_path = os.path.join(project_root, "config", "config.json")
        self.software_path = os.path.join(project_root, "config", "software.json")
        self.config_data: List[Dict] = []
        self.software_data: Dict = {}
        self._load_configs()
        if validate:
            self.validate_configs()
    
    def _load_configs(self):
        """加载配置文件"""
        self.config_data = self._load_json(self.config_path)
        self.software_data = self._load_json(self.software_path)
    
    def _load_json(self, file_path: str) -> Dict:
        """加载JSON文件并支持环境变量替换"""
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        content = self._replace_env_variables(content)
        return json.loads(content)
    
    def _replace_env_variables(self, content: str) -> str:
        """替换字符串中的环境变量"""
        import re
        pattern = r'\$\{([^:-]+)(?::-([^}]+))?\}'
        def replace_var(match):
            var_name = match.group(1)
            default_value = match.group(2) if match.group(2) else match.group(0)
            return os.environ.get(var_name, default_value)
        content = re.sub(pattern, replace_var, content)
        pattern = r'\$(\w+)'
        def replace_var_simple(match):
            var_name = match.group(1)
            return os.environ.get(var_name, match.group(0))
        content = re.sub(pattern, replace_var_simple, content)
        return content

    def _get_software_key(self, key: str) -> str:
        """获取 software.json 中对应的 key，处理下划线和连字符的转换"""
        normalized_key = key.lower().replace("_version", "")
        normalized_key_with_dash = normalized_key.replace("_", "-")
        normalized_key_with_underscore = normalized_key.replace("-", "_")
        
        if normalized_key in self.software_data:
            return normalized_key
        if normalized_key_with_dash in self.software_data:
            return normalized_key_with_dash
        if normalized_key_with_underscore in self.software_data:
            return normalized_key_with_underscore
        return normalized_key
    
    def get_config(self, index: Union[str, int]) -> Dict:
        """获取指定索引的配置"""
        if index == "test":
            return next((item for item in self.config_data if item.get("index") == "test"), {})
        index = int(index)
        return next((item for item in self.config_data if item.get("index") == index), {})
    
    def get_all_indices(self) -> List[Union[int, str]]:
        """获取所有配置索引"""
        return [item.get("index") for item in self.config_data]
    
    def get_software_info(self, software: str) -> Dict:
        """获取软件信息"""
        return self.software_data.get(software, {})
    
    def get_global_tag(self) -> str:
        """获取全局标签"""
        return self.software_data.get("global_tag", {}).get("version", "test")
    
    def validate_configs(self) -> bool:
        """验证配置的正确性"""
        errors = []
        
        if not isinstance(self.config_data, list):
            errors.append("config.json 必须是列表格式")
            raise ConfigValidationError(errors)
        
        indices = set()
        for item in self.config_data:
            if not isinstance(item, dict):
                errors.append("配置项必须是字典格式")
                continue
            
            if "index" not in item:
                errors.append("配置项缺少index字段")
            else:
                index = item["index"]
                if index in indices:
                    errors.append(f"配置索引 {index} 重复")
                indices.add(index)
                
                if index != "test" and not isinstance(index, int):
                    errors.append(f"配置项 index 必须是整数或 'test'，当前值: {index}")
            
            required_fields = ["name", "softwares"]
            for field in required_fields:
                if field not in item:
                    errors.append(f"配置项缺少{field}字段")
            
            if "softwares" in item and not isinstance(item["softwares"], list):
                errors.append("softwares必须是列表格式")
            
            if "base" in item:
                if not isinstance(item["base"], dict):
                    errors.append("base必须是字典格式")
                elif "index" not in item["base"]:
                    errors.append("base缺少index字段")
        
        if not isinstance(self.software_data, dict):
            errors.append("software.json 必须是字典格式")
        
        if "global_tag" not in self.software_data:
            errors.append("software.json 缺少global_tag字段")
        
        if errors:
            error_msg = "配置验证失败:\n" + "\n".join(f"  - {e}" for e in errors)
            logger.error(error_msg)
            raise ConfigValidationError(error_msg)
        
        logger.info("配置文件验证通过")
        return True

    def get_dependency_order(self) -> List[int]:
        """获取构建依赖顺序"""
        dependency_map = {}
        for item in self.config_data:
            index = item.get("index")
            if isinstance(index, int):
                base_index = item.get("base", {}).get("index")
                if base_index and isinstance(base_index, int):
                    dependency_map[index] = base_index
        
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
        pass
    
    def get_device_specific_config(self, device: str, index: int) -> Dict:
        """获取设备特定的配置"""
        config = copy.deepcopy(self.get_config(index))
        if "softwares" in config:
            config["softwares"] = [device if item == "device_place" else item for item in config["softwares"]]
        config["device"] = device
        return config
    
    def has_device_place(self, index: Union[str, int]) -> bool:
        """检查指定index的配置是否包含device_place"""
        config = self.get_config(index)
        return "device_place" in config.get("softwares", [])
