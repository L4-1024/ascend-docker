#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
构建上下文层。

集中管理项目路径、配置文件和软件清单，避免构建流程中反复读取 JSON。
"""
import copy
import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Union

from config_loader import load_config_data
from config_validator import validate_build_config
from tools import resolve_env_var


DEFAULT_REGISTRY = "swr.cn-north-4.myhuaweicloud.com/ascend-sact"
BASE_UBUNTU_IMAGE = "swr.cn-south-1.myhuaweicloud.com/ascendhub/ubuntu:24.04-base"


@dataclass
class BuildContext:
    """一次构建运行所需的稳定上下文。"""

    project_root: str
    registry: str = DEFAULT_REGISTRY
    strict_config: bool = True
    config_data: List[Dict[str, Any]] = field(init=False)
    software_data: Dict[str, Any] = field(init=False)
    devices_data: Dict[str, Any] = field(init=False)

    def __post_init__(self) -> None:
        self.project_root = os.path.abspath(self.project_root)
        config_path = os.path.join(self.project_root, "config", "config.json")
        if os.path.exists(config_path):
            self.config_data = load_config_data(self.project_root)
        elif self.strict_config:
            raise FileNotFoundError(config_path)
        else:
            self.config_data = []
        self.software_data = self._load_json("config", "software.json")
        devices_path = os.path.join(self.project_root, "config", "devices.json")
        if os.path.exists(devices_path):
            self.devices_data = self._load_json("config", "devices.json")
        elif self.strict_config:
            raise FileNotFoundError(devices_path)
        else:
            self.devices_data = {}

        if not isinstance(self.config_data, list):
            raise ValueError("config/config.json 必须是列表格式")
        if not isinstance(self.software_data, dict):
            raise ValueError("config/software.json 必须是字典格式")
        if not isinstance(self.devices_data, dict):
            raise ValueError("config/devices.json 必须是字典格式")

        if self.strict_config:
            errors = validate_build_config(self.config_data, self.software_data, self.project_root)
            if errors:
                raise ValueError("配置验证失败:\n" + "\n".join(f"  - {error}" for error in errors))

    def _load_json(self, *parts: str) -> Any:
        file_path = os.path.join(self.project_root, *parts)
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)

    @property
    def global_tag(self) -> str:
        version = self.software_data.get("global_tag", {}).get("version", "test")
        return resolve_env_var(version) or "test"

    @property
    def tmp_dir(self) -> str:
        return os.path.join(self.project_root, "tmp")

    @property
    def logs_dir(self) -> str:
        return os.path.join(self.project_root, "logs")

    def dockerfile_path(self, filename: str) -> str:
        return os.path.join(self.project_root, "dockerfiles", filename)

    def get_config(self, index: Union[int, str]) -> Dict[str, Any]:
        normalized_index = int(index)

        for item in self.config_data:
            if item.get("index") == normalized_index:
                return copy.deepcopy(item)
        raise KeyError(f"未找到索引为 {index} 的构建配置")

    def all_indices(self) -> List[str]:
        """返回配置中声明的全部构建索引。"""
        return [str(item["index"]) for item in self.config_data]

    def target_choices(self) -> List[str]:
        """返回 CLI 可接受的构建目标。"""
        return self.all_indices() + ["npu"]

    def enabled_devices(self) -> List[str]:
        """返回启用的设备类型。"""
        return [
            device
            for device, info in self.devices_data.items()
            if info.get("enabled", True)
        ]

    def device_choices(self) -> List[str]:
        """返回 CLI 可接受的设备选项。"""
        return self.enabled_devices() + ["all"]

    def release_device_name(self, device: str) -> str:
        """返回用于发布镜像名的设备后缀。"""
        return self.devices_data.get(device, {}).get("release_suffix", device)

    def indices_by_type(self, image_type: str) -> List[str]:
        """按镜像类型返回构建索引。"""
        return [
            str(item["index"])
            for item in self.config_data
            if item.get("type") == image_type
        ]

    def npu_targets(self) -> List[str]:
        """返回 public npu 目标展开后的索引序列。"""
        npu_indices = set(self.indices_by_type("npu"))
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

        return [index for index in self.all_indices() if index in expanded]

    def has_device_variant(self, index: Union[int, str]) -> bool:
        """检查构建配置是否包含设备变体标记。"""
        return "device_variant" in self.get_config(index).get("softwares", [])

    def device_variant_indices(self) -> List[str]:
        """返回需要按设备分叉构建的索引。"""
        return [
            str(item["index"])
            for item in self.config_data
            if "device_variant" in item.get("softwares", [])
        ]

    def release_indices(self) -> List[str]:
        """返回会发布最终镜像 tag 的索引。"""
        return [
            str(item["index"])
            for item in self.config_data
            if item.get("release_image", False)
        ]

    def build_dependencies(self) -> Dict[str, Union[str, None]]:
        """返回镜像构建依赖关系。"""
        dependencies: Dict[str, Union[str, None]] = {}
        for item in self.config_data:
            index = str(item["index"])
            base = item.get("base", {})
            dependencies[index] = str(base["index"]) if base and "index" in base else None
        return dependencies

    def prepare_steps(self, index: Union[int, str]) -> List[str]:
        """返回指定构建层需要提前准备的本地依赖步骤。"""
        return list(self.get_config(index).get("prepare", []))

    def get_device_build_params(self, index: Union[int, str], device: str) -> Dict[str, Any]:
        build_config = self.get_config(index)
        build_config["softwares"] = [
            device if item == "device_variant" else item
            for item in build_config.get("softwares", [])
        ]
        build_config["device"] = device
        return build_config

    def software_version(self, software: str) -> str:
        info = self.software_data.get(software, {})
        if not isinstance(info, dict):
            return ""
        return info.get("version", "")

    def software_description(self, software: str) -> str:
        info = self.software_data.get(software, {})
        if not isinstance(info, dict):
            return "-"
        return info.get("description", "-")
