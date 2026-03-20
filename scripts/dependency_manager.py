#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
依赖关系管理模块
负责分析和管理镜像之间的依赖关系
"""
import json
import logging
import os
from typing import Dict, List, Optional, Set

logger = logging.getLogger(__name__)

PROJECT_ROOT: Optional[str] = None
_dependencies_cache: Optional[Dict[str, Optional[str]]] = None
_config_cache: Optional[List[Dict]] = None

def set_project_root(root: str) -> None:
    """设置项目根目录"""
    global PROJECT_ROOT, _dependencies_cache, _config_cache
    PROJECT_ROOT = root
    _dependencies_cache = None
    _config_cache = None

def _load_config() -> List[Dict]:
    """加载配置文件并缓存结果"""
    global _config_cache
    if _config_cache is None:
        config_path = os.path.join(PROJECT_ROOT, "config", "config.json")
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                build_data = json.load(f)
                if not isinstance(build_data, list):
                    logger.error("config.json 必须是列表格式")
                    return []
                _config_cache = build_data
        except Exception as e:
            logger.error(f"加载配置文件失败: {str(e)}")
            return []
    return _config_cache

def get_build_dependencies() -> Dict[str, Optional[str]]:
    """获取所有镜像的依赖关系"""
    global _dependencies_cache
    if _dependencies_cache is None:
        build_data = _load_config()
        dependencies: Dict[str, Optional[str]] = {}
        for config in build_data:
            index = str(config.get("index", ""))
            base_config = config.get("base", {})
            if base_config and "index" in base_config:
                dependencies[index] = str(base_config["index"])
            else:
                dependencies[index] = None
        _dependencies_cache = dependencies
    return _dependencies_cache

def topological_sort_with_levels(targets: List[str]) -> List[List[str]]:
    """对构建任务进行拓扑排序，并返回构建层级"""
    dependencies = get_build_dependencies()
    
    target_set = set(targets)
    filtered_deps = {k: v for k, v in dependencies.items() if k in target_set}
    
    in_degree: Dict[str, int] = {node: 0 for node in filtered_deps}
    for node, dep in filtered_deps.items():
        if dep and dep in filtered_deps:
            in_degree[node] += 1
    
    levels: List[List[str]] = []
    current_level = [node for node, degree in in_degree.items() if degree == 0]
    
    while current_level:
        levels.append(current_level)
        next_level: List[str] = []
        
        for node in current_level:
            for next_node, dep in filtered_deps.items():
                if dep == node:
                    in_degree[next_node] -= 1
                    if in_degree[next_node] == 0:
                        next_level.append(next_node)
        
        current_level = next_level
    
    return levels

def has_device_place(index: str) -> bool:
    """检查指定index的配置是否包含device_place"""
    if index == "test":
        return False
    try:
        build_data = _load_config()
        index_int = int(index)
        build_config = next(
            (build_config for build_config in build_data 
             if build_config.get("index") == index_int),
            None
        )
        if not build_config:
            logger.warning(f"未找到索引为 {index} 的配置")
            return False
        return "device_place" in build_config.get("softwares", [])
    except ValueError:
        logger.warning(f"无效的索引值: {index}")
        return False
    except Exception as e:
        logger.error(f"检查 device_place 失败: {str(e)}")
        return False

def classify_images_by_device(targets: List[str], devices: List[str]) -> tuple:
    """将镜像分类为共用镜像和设备专用镜像"""
    common_indices: List[str] = []
    device_specific_indices: Dict[str, List[str]] = {device: [] for device in devices}
    
    for index in targets:
        if has_device_place(index):
            for device in devices:
                device_specific_indices[device].append(index)
        else:
            if index not in common_indices:
                common_indices.append(index)
    
    return common_indices, device_specific_indices

def get_valid_indices() -> List[str]:
    """获取所有有效的配置索引"""
    config = _load_config()
    return [str(item.get("index", "")) for item in config if item.get("index")]

def validate_target(target: str) -> bool:
    """验证构建目标是否有效"""
    valid_targets = {"1", "2", "3", "4", "5", "6", "7", "test", "npu"}
    return target in valid_targets