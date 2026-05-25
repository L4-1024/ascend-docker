#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
依赖关系管理模块
负责分析和管理镜像之间的依赖关系
"""
import logging
import os
from typing import Any, Dict, List, Optional

from build_system.config.loader import load_build_config
from build_system.config.loader import load_config_data

logger = logging.getLogger(__name__)

PROJECT_ROOT: Optional[str] = None
_dependencies_cache: Optional[Dict[str, Optional[str]]] = None
_config_cache: Optional[List[Dict]] = None
_build_config_cache: Optional[Dict[str, Any]] = None

def set_project_root(root: str) -> None:
    """设置项目根目录"""
    global PROJECT_ROOT, _dependencies_cache, _config_cache, _build_config_cache
    PROJECT_ROOT = root
    _dependencies_cache = None
    _config_cache = None
    _build_config_cache = None

def _load_build_config() -> Dict[str, Any]:
    """加载构建图入口并缓存结果。"""
    global _build_config_cache
    if _build_config_cache is None:
        try:
            _build_config_cache = load_build_config(PROJECT_ROOT)
        except Exception as e:
            logger.error(f"加载构建图入口失败: {str(e)}")
            return {"targets": {}}
    return _build_config_cache

def _load_config() -> List[Dict]:
    """加载配置文件并缓存结果"""
    global _config_cache
    if _config_cache is None:
        try:
            build_data = load_config_data(PROJECT_ROOT)
            if not isinstance(build_data, list):
                logger.error("config/layers 配置必须是列表格式")
                return []
            _config_cache = build_data
        except Exception as e:
            logger.error(f"加载配置文件失败: {str(e)}")
            return []
    return _config_cache

def get_build_dependencies(context: Optional[Any] = None) -> Dict[str, Optional[str]]:
    """获取所有镜像的依赖关系"""
    if context is not None:
        return context.build_dependencies()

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

def get_all_indices(context: Optional[Any] = None) -> List[str]:
    """返回配置中声明的全部构建索引。"""
    if context is not None:
        return context.all_indices()
    return [str(config["index"]) for config in _load_config()]

def get_indices_by_type(image_type: str, context: Optional[Any] = None) -> List[str]:
    """按镜像类型返回构建索引。"""
    if context is not None:
        return context.indices_by_type(image_type)
    return [
        str(config["index"])
        for config in _load_config()
        if config.get("type") == image_type
    ]

def get_public_targets(context: Optional[Any] = None) -> List[str]:
    """返回按构建场景推导的公共构建目标名。"""
    if context is not None:
        return context.public_targets()
    return list(_load_build_config().get("targets", {}).keys())

def get_public_target_indices(target_name: str, context: Optional[Any] = None) -> List[str]:
    """返回公共构建目标展开后的索引序列。"""
    if context is not None:
        return context.public_target_indices(target_name)

    target = _load_build_config().get("targets", {}).get(target_name, {})
    if "final_layers" in target:
        roots = [str(layer) for layer in target["final_layers"]]
    elif "roots" in target:
        roots = [str(root) for root in target["roots"]]
    elif "type" in target:
        roots = get_indices_by_type(target["type"])
    else:
        return []

    dependencies = get_build_dependencies()
    expanded = set(roots)
    pending = list(roots)
    while pending:
        current = pending.pop()
        parent = dependencies.get(current)
        if parent and parent not in expanded:
            expanded.add(parent)
            pending.append(parent)
    return [index for index in get_all_indices() if index in expanded]

def get_npu_targets(context: Optional[Any] = None) -> List[str]:
    """返回 public npu 目标展开后的索引序列。"""
    return get_public_target_indices("npu", context)

def get_device_variant_indices(context: Optional[Any] = None) -> List[str]:
    """返回需要按设备分叉构建的索引。"""
    if context is not None:
        return context.device_variant_indices()
    return [
        str(config["index"])
        for config in _load_config()
        if config.get("device_variant", False)
    ]

def get_release_indices(context: Optional[Any] = None) -> List[str]:
    """返回会发布最终镜像 tag 的索引。"""
    if context is not None:
        return context.release_indices()
    return [
        str(config["index"])
        for config in _load_config()
        if config.get("release_image", False)
    ]

def topological_sort_with_levels(targets: List[str], context: Optional[Any] = None) -> List[List[str]]:
    """对构建任务进行拓扑排序，并返回构建层级"""
    dependencies = get_build_dependencies(context)
    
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

def has_device_variant(index: str, context: Optional[Any] = None) -> bool:
    """检查指定 index 的配置是否包含设备变体标记。"""
    if context is not None:
        try:
            return context.has_device_variant(index)
        except KeyError:
            logger.warning(f"未找到索引为 {index} 的配置")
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
        return bool(build_config.get("device_variant", False))
    except ValueError:
        logger.warning(f"无效的索引值: {index}")
        return False
    except Exception as e:
        logger.error(f"检查设备变体标记失败: {str(e)}")
        return False

def classify_images_by_device(targets: List[str], devices: List[str], context: Optional[Any] = None) -> tuple:
    """将镜像分类为共用镜像和设备专用镜像"""
    common_indices: List[str] = []
    device_specific_indices: Dict[str, List[str]] = {device: [] for device in devices}
    
    for index in targets:
        if has_device_variant(index, context):
            for device in devices:
                device_specific_indices[device].append(index)
        else:
            if index not in common_indices:
                common_indices.append(index)
    
    return common_indices, device_specific_indices
