#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
依赖关系管理模块
负责分析和管理镜像之间的依赖关系
"""
import json
import logging

logger = logging.getLogger(__name__)

PROJECT_ROOT = None

def set_project_root(root):
    """设置项目根目录"""
    global PROJECT_ROOT
    PROJECT_ROOT = root

def get_build_dependencies():
    """获取所有镜像的依赖关系"""
    config_path = f"{PROJECT_ROOT}/config/config.json"
    with open(config_path, "r", encoding="utf-8") as f:
        build_data = json.load(f)
        assert isinstance(build_data, list)
    
    dependencies = {}
    for config in build_data:
        index = str(config.get("index", ""))
        base_config = config.get("base", {})
        if base_config and "index" in base_config:
            dependencies[index] = str(base_config["index"])
        else:
            dependencies[index] = None
    
    return dependencies

def topological_sort_with_levels(targets):
    """对构建任务进行拓扑排序，并返回构建层级"""
    dependencies = get_build_dependencies()
    
    target_set = set(targets)
    filtered_deps = {k: v for k, v in dependencies.items() if k in target_set}
    
    in_degree = {node: 0 for node in filtered_deps}
    for node, dep in filtered_deps.items():
        if dep and dep in filtered_deps:
            in_degree[node] += 1
    
    levels = []
    current_level = [node for node, degree in in_degree.items() if degree == 0]
    
    while current_level:
        levels.append(current_level)
        next_level = []
        
        for node in current_level:
            for next_node, dep in filtered_deps.items():
                if dep == node:
                    in_degree[next_node] -= 1
                    if in_degree[next_node] == 0:
                        next_level.append(next_node)
        
        current_level = next_level
    
    return levels

def has_device_place(index):
    """检查指定index的配置是否包含device_place"""
    if index == "test":
        return False
    try:
        config_path = f"{PROJECT_ROOT}/config/config.json"
        with open(config_path, "r", encoding="utf-8") as f:
            build_data = json.load(f)
            assert isinstance(build_data, list)
            build_config = next(
                build_config for build_config in build_data 
                if build_config.get("index") == int(index)
            )
            return "device_place" in build_config.get("softwares", [])
    except:
        return False

def classify_images_by_device(targets, devices):
    """将镜像分类为共用镜像和设备专用镜像"""
    common_indices = []
    device_specific_indices = {device: [] for device in devices}
    
    for index in targets:
        if has_device_place(index):
            for device in devices:
                device_specific_indices[device].append(index)
        else:
            if index not in common_indices:
                common_indices.append(index)
    
    return common_indices, device_specific_indices