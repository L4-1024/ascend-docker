#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build configuration validation."""
import os
from typing import Dict, List, Set

VALID_TYPES = {"common", "gpu", "npu"}


def _detect_cycle(index: str, dependencies: Dict[str, str], visiting: Set[str], visited: Set[str]) -> bool:
    if index in visited:
        return False
    if index in visiting:
        return True
    visiting.add(index)
    parent = dependencies.get(index)
    if parent and _detect_cycle(parent, dependencies, visiting, visited):
        return True
    visiting.remove(index)
    visited.add(index)
    return False


def validate_build_config(config_data: List[dict], software_data: Dict, project_root: str) -> List[str]:
    """Return validation errors for build config."""
    errors: List[str] = []
    if not isinstance(config_data, list):
        return ["config/layers 配置必须是列表格式"]

    indices: Set[int] = set()
    index_order: List[str] = []
    for item in config_data:
        if not isinstance(item, dict):
            errors.append("配置项必须是字典格式")
            continue

        index = item.get("index")
        if not isinstance(index, int):
            errors.append(f"配置项 index 必须是整数，当前值: {index}")
            continue
        if index in indices:
            errors.append(f"配置索引 {index} 重复")
        indices.add(index)
        index_order.append(str(index))

        for field in ("name", "type", "tag"):
            if field not in item:
                errors.append(f"配置 {index} 缺少 {field} 字段")

        if item.get("type") not in VALID_TYPES:
            errors.append(f"配置 {index} type 不受支持: {item.get('type')}")
        if "device_variant" in item and not isinstance(item["device_variant"], bool):
            errors.append(f"配置 {index} device_variant 必须是布尔值")
        base = item.get("base")
        if index == 1:
            if base:
                errors.append("配置 1 不应声明 base")
        elif not isinstance(base, dict) or "index" not in base:
            errors.append(f"配置 {index} 缺少 base.index")

        dockerfile = os.path.join(project_root, "dockerfiles", f"{index}-{item.get('name')}.dockerfile")
        if item.get("name") and not os.path.exists(dockerfile):
            errors.append(f"配置 {index} 缺少 Dockerfile: {os.path.basename(dockerfile)}")

        contract = item.get("contract", {})
        if contract and not isinstance(contract, dict):
            errors.append(f"配置 {index} contract 必须是对象")
        if contract.get("heavy_build") is False:
            dockerfile_content = ""
            if os.path.exists(dockerfile):
                with open(dockerfile, "r", encoding="utf-8") as f:
                    dockerfile_content = f.read()
            forbidden = ["git clone", "COPY cache/cann", "COPY cache/triton_ascend", "conda create"]
            for pattern in forbidden:
                if pattern in dockerfile_content:
                    errors.append(f"配置 {index} contract heavy_build=false 但 Dockerfile 包含重构建指令: {pattern}")

    index_set = {str(index) for index in indices}
    dependencies: Dict[str, str] = {}
    for item in config_data:
        index = str(item.get("index"))
        base = item.get("base") or {}
        if "index" in base:
            parent = str(base["index"])
            dependencies[index] = parent
            if parent not in index_set:
                errors.append(f"配置 {index} base.index 不存在: {parent}")

    visited: Set[str] = set()
    for index in index_set:
        if _detect_cycle(index, dependencies, set(), visited):
            errors.append(f"配置依赖存在环: {index}")
            break

    release_indices = [str(item["index"]) for item in config_data if item.get("release_image", False)]
    release_latest_indices = [str(item["index"]) for item in config_data if item.get("release_latest", False)]
    if len(release_indices) != 1:
        errors.append(f"最终发布层必须唯一，当前为 {release_indices}")
    if release_latest_indices and release_latest_indices != release_indices:
        errors.append(f"release_latest 只能出现在最终发布层，当前为 {release_latest_indices}")
    if release_indices and release_indices[0] != max(index_order, key=int):
        errors.append(f"最终发布层必须是当前链路最后一层，当前为 {release_indices[0]}")

    if not isinstance(software_data, dict):
        errors.append("artifact 软件坐标必须是字典格式")
    elif "global_tag" not in software_data:
        errors.append("artifact 软件坐标缺少 global_tag 字段")

    return errors
