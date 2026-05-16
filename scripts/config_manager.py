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
from typing import Dict, List, Union

from config_loader import load_config_data, load_json_file, replace_env_variables
from config_validator import validate_build_config

logger = logging.getLogger(__name__)

class ConfigValidationError(Exception):
    """配置验证异常"""
    pass

class ConfigManager:
    """配置管理类"""
    
    VALID_DEVICE_TYPES = {"a2", "a3", "a5"}
    
    def __init__(self, project_root: str, validate: bool = True):
        """初始化配置管理器"""
        self.project_root = project_root
        self.config_path = os.path.join(project_root, "config", "config.json")
        self.software_path = os.path.join(project_root, "config", "software.json")
        self.devices_path = os.path.join(project_root, "config", "devices.json")
        self.config_data: List[Dict] = []
        self.software_data: Dict = {}
        self.devices_data: Dict = {}
        self._load_configs()
        if validate:
            self.validate_configs()
    
    def _load_configs(self):
        """加载配置文件"""
        self.config_data = load_config_data(self.project_root, resolve_env=True)
        self.software_data = self._load_json(self.software_path)
        self.devices_data = self._load_json(self.devices_path)
    
    def _load_json(self, file_path: str) -> Dict:
        """加载JSON文件并支持环境变量替换"""
        return load_json_file(file_path, resolve_env=True)
    
    def _replace_env_variables(self, content: str) -> str:
        """替换字符串中的环境变量"""
        return replace_env_variables(content)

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
        index = int(index)
        return next((item for item in self.config_data if item.get("index") == index), {})
    
    def get_all_indices(self) -> List[Union[int, str]]:
        """获取所有配置索引"""
        return [item.get("index") for item in self.config_data]

    @property
    def valid_index_types(self) -> set:
        """从配置动态推导有效构建索引。"""
        return set(self.get_all_indices())

    def get_indices_by_type(self, image_type: str) -> List[str]:
        """按镜像类型返回构建索引。"""
        return [
            str(item["index"])
            for item in self.config_data
            if item.get("type") == image_type
        ]

    def get_npu_targets(self) -> List[str]:
        """返回 public npu 目标展开后的索引序列。"""
        npu_indices = set(self.get_indices_by_type("npu"))
        dependencies = {
            str(item["index"]): str(item["base"]["index"])
            for item in self.config_data
            if item.get("base") and "index" in item["base"]
        }
        expanded = set(npu_indices)
        pending = list(npu_indices)

        while pending:
            current = pending.pop()
            parent = dependencies.get(current)
            if parent and parent not in expanded:
                expanded.add(parent)
                pending.append(parent)

        return [str(index) for index in self.get_all_indices() if str(index) in expanded]

    def get_device_variant_indices(self) -> List[str]:
        """返回需要按设备分叉构建的索引。"""
        return [
            str(item["index"])
            for item in self.config_data
            if "device_variant" in item.get("softwares", [])
        ]

    def get_release_indices(self) -> List[str]:
        """返回会发布最终镜像 tag 的索引。"""
        return [
            str(item["index"])
            for item in self.config_data
            if item.get("release_image", False)
        ]
    
    def get_software_info(self, software: str) -> Dict:
        """获取软件信息"""
        return self.software_data.get(software, {})
    
    def get_global_tag(self) -> str:
        """获取全局标签"""
        return self.software_data.get("global_tag", {}).get("version", "test")
    
    def validate_configs(self) -> bool:
        """验证配置的正确性"""
        errors = validate_build_config(self.config_data, self.software_data, self.project_root)
        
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
    
    def get_device_specific_config(self, device: str, index: int) -> Dict:
        """获取设备特定的配置"""
        config = copy.deepcopy(self.get_config(index))
        if "softwares" in config:
            config["softwares"] = [
                device if item == "device_variant" else item
                for item in config["softwares"]
            ]
        config["device"] = device
        return config
    
    def has_device_variant(self, index: Union[str, int]) -> bool:
        """检查指定 index 的配置是否包含设备变体标记。"""
        config = self.get_config(index)
        return "device_variant" in config.get("softwares", [])
