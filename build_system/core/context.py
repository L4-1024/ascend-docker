#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
构建上下文层。

集中管理项目路径、配置文件和软件坐标，避免构建流程中反复读取 JSON。
"""
import copy
import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Union

from build_system.config.loader import load_build_config
from build_system.config.loader import load_config_data
from build_system.config.validator import validate_build_config
from build_system.artifacts.manager import artifact_image_coordinates
from build_system.artifacts.manager import layer_artifact_build_args
from build_system.artifacts.manager import prepare_steps_for_layer
from build_system.artifacts.manager import resolve_env_var


DEFAULT_REGISTRY = "swr.cn-north-4.myhuaweicloud.com/ascend-sact"
BASE_UBUNTU_IMAGE = "swr.cn-south-1.myhuaweicloud.com/ascendhub/ubuntu:24.04-base"

@dataclass
class BuildContext:
    """一次构建运行所需的稳定上下文。"""

    project_root: str
    registry: str = DEFAULT_REGISTRY
    strict_config: bool = True
    build_config: Dict[str, Any] = field(init=False)
    config_data: List[Dict[str, Any]] = field(init=False)
    software_data: Dict[str, Any] = field(init=False)
    devices_data: Dict[str, Any] = field(init=False)

    def __post_init__(self) -> None:
        self.project_root = os.path.abspath(self.project_root)
        layers_path = os.path.join(self.project_root, "config", "layers")
        if os.path.isdir(layers_path):
            self.build_config = load_build_config(self.project_root)
            self.config_data = load_config_data(self.project_root)
        elif self.strict_config:
            raise FileNotFoundError(layers_path)
        else:
            self.build_config = {"targets": {}}
            self.config_data = []
        self.software_data = artifact_image_coordinates()
        devices_path = os.path.join(self.project_root, "config", "manifests", "devices.json")
        if os.path.exists(devices_path):
            self.devices_data = self._load_json("config", "manifests", "devices.json")
        elif self.strict_config:
            raise FileNotFoundError(devices_path)
        else:
            self.devices_data = {}

        if not isinstance(self.config_data, list):
            raise ValueError("config/layers 配置必须是列表格式")
        if not isinstance(self.software_data, dict):
            raise ValueError("artifact 软件坐标必须是字典格式")
        if not isinstance(self.devices_data, dict):
            raise ValueError("config/manifests/devices.json 必须是字典格式")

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
        return os.path.join(self.project_root, "cache")

    @property
    def logs_dir(self) -> str:
        return os.path.join(self.project_root, "logs", "build")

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
        return self.all_indices() + self.public_targets()

    def enabled_devices(self) -> List[str]:
        """返回启用的设备类型。"""
        return [
            device
            for device, info in self.devices_data.items()
            if info.get("enabled", True)
        ]

    def device_choices(self) -> List[str]:
        """返回 CLI 可接受的设备选项。"""
        return self.enabled_devices() + ["gpu", "all"]

    def release_device_name(self, device: str) -> str:
        """返回用于发布镜像名的设备后缀。"""
        return self.devices_data.get(device, {}).get("release_suffix", device)

    def cann_ops_package(self, device: str) -> str:
        """返回设备对应的 CANN ops 包名前缀。"""
        package = self.devices_data.get(device, {}).get("cann_ops_package", "")
        if not package:
            raise ValueError(f"不支持的设备类型或缺少 cann_ops_package: {device}")
        return package

    def cann_chip(self, device: str) -> str:
        """返回设备对应的 CANN toolkit chip 参数。"""
        chip = self.devices_data.get(device, {}).get("chip", "")
        if not chip:
            raise ValueError(f"不支持的设备类型或缺少 chip: {device}")
        return chip

    def indices_by_type(self, image_type: str) -> List[str]:
        """按镜像类型返回构建索引。"""
        return [
            str(item["index"])
            for item in self.config_data
            if item.get("type") == image_type
        ]

    def public_targets(self) -> List[str]:
        """返回按构建场景推导的公共构建目标名。"""
        return list(self.build_config.get("targets", {}).keys())

    def target_final_layers(self, target_name: str) -> List[str]:
        """返回公共构建目标的最终层。"""
        target = self.build_config.get("targets", {}).get(target_name, {})
        if "final_layers" in target:
            return [str(layer) for layer in target["final_layers"]]
        if "roots" in target:
            return [str(root) for root in target["roots"]]
        if "type" in target:
            return self.indices_by_type(target["type"])
        return []

    def expand_target_final_layers(self, final_layers: List[str]) -> List[str]:
        """根据最终层和 base.index 反向展开完整依赖链。"""
        dependencies = self.build_dependencies()
        expanded = set(final_layers)
        pending = list(final_layers)
        while pending:
            current = pending.pop()
            parent = dependencies.get(current)
            if parent and parent not in expanded:
                expanded.add(parent)
                pending.append(parent)
        return [index for index in self.all_indices() if index in expanded]

    def public_target_indices(self, target_name: str) -> List[str]:
        """返回公共构建目标展开后的索引序列。"""
        final_layers = self.target_final_layers(target_name)
        if not final_layers:
            raise KeyError(f"未找到公共构建目标: {target_name}")
        return self.expand_target_final_layers(final_layers)

    def npu_targets(self) -> List[str]:
        """返回 public npu 目标展开后的索引序列。"""
        return self.public_target_indices("npu")

    def has_device_variant(self, index: Union[int, str]) -> bool:
        """检查构建配置是否需要按设备分叉。"""
        return bool(self.get_config(index).get("device_variant", False))

    def device_variant_indices(self) -> List[str]:
        """返回需要按设备分叉构建的索引。"""
        return [
            str(item["index"])
            for item in self.config_data
            if item.get("device_variant", False)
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
        """返回指定构建层由 artifact 元数据声明的本地依赖准备步骤。"""
        return prepare_steps_for_layer(self.get_config(index))

    def build_arg_chain(self, index: Union[int, str]) -> Dict[str, Any]:
        """返回从依赖链到当前层的 artifact 和层配置构建参数。"""
        dependencies = self.build_dependencies()
        chain: List[str] = []
        current = str(index)
        while current:
            chain.append(current)
            current = dependencies.get(current)

        merged_args: Dict[str, Any] = {}
        for layer_index in reversed(chain):
            layer_config = self.get_config(layer_index)
            merged_args.update(layer_artifact_build_args(layer_config))
            merged_args.update(layer_config.get("arg", {}))
        return merged_args

    def get_device_build_params(self, index: Union[int, str], device: str) -> Dict[str, Any]:
        build_config = self.get_config(index)
        artifact_args = layer_artifact_build_args(build_config)
        if artifact_args:
            merged_args = dict(artifact_args)
            merged_args.update(build_config.get("arg", {}))
            build_config["arg"] = merged_args
        build_config["device_bound"] = device
        return build_config

    def software_version(self, software: str) -> str:
        info = self.software_data.get(software, {})
        if not isinstance(info, dict):
            return ""
        return info.get("version", "")

    def software_description(self, software: str) -> str:
        if software in self.devices_data:
            return self.devices_data[software].get("description", "-")
        info = self.software_data.get(software, {})
        if not isinstance(info, dict):
            return "-"
        return info.get("description", "-")
