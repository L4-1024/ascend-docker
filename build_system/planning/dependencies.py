#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dependency graph and device-specific classification.

All functions require a BuildContext parameter. There is no global state.
"""
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def get_build_dependencies(context) -> Dict[str, Optional[str]]:
    """获取所有镜像的依赖关系"""
    return context.build_dependencies()


def get_all_indices(context) -> List[str]:
    """返回配置中声明的全部构建索引。"""
    return context.all_indices()


def get_indices_by_type(context, image_type: str) -> List[str]:
    """按镜像类型返回构建索引。"""
    return context.indices_by_type(image_type)


def get_public_targets(context) -> List[str]:
    """返回按构建场景推导的公共构建目标名。"""
    return context.public_targets()


def get_public_target_indices(context, target_name: str) -> List[str]:
    """返回公共构建目标展开后的索引序列。"""
    return context.public_target_indices(target_name)


def get_npu_targets(context) -> List[str]:
    """返回 public npu 目标展开后的索引序列。"""
    return context.public_target_indices("npu")


def get_device_variant_indices(context) -> List[str]:
    """返回需要按设备分叉构建的索引。"""
    return context.device_variant_indices()


def get_release_indices(context) -> List[str]:
    """返回会发布最终镜像 tag 的索引。"""
    return context.release_indices()


def topological_sort_with_levels(targets: List[str], context) -> List[List[str]]:
    """对构建任务进行拓扑排序，并返回构建层级"""
    dependencies = context.build_dependencies()
    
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


def has_device_variant(context, index) -> bool:
    """检查指定 index 的配置是否包含设备变体标记。"""
    try:
        return context.has_device_variant(index)
    except KeyError:
        logger.warning(f"未找到索引为 {index} 的配置")
        return False


def classify_images_by_device(targets: List[str], devices: List[str], context) -> tuple:
    """将镜像分类为共用镜像和设备专用镜像"""
    common_indices: List[str] = []
    device_specific_indices: Dict[str, List[str]] = {device: [] for device in devices}
    
    for index in targets:
        if has_device_variant(context, index):
            for device in devices:
                device_specific_indices[device].append(index)
        else:
            if index not in common_indices:
                common_indices.append(index)
    
    return common_indices, device_specific_indices
