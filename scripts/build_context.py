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

    def __post_init__(self) -> None:
        self.project_root = os.path.abspath(self.project_root)
        config_path = os.path.join(self.project_root, "config", "config.json")
        if os.path.exists(config_path):
            self.config_data = self._load_json("config", "config.json")
        elif self.strict_config:
            raise FileNotFoundError(config_path)
        else:
            self.config_data = []
        self.software_data = self._load_json("config", "software.json")

        if not isinstance(self.config_data, list):
            raise ValueError("config/config.json 必须是列表格式")
        if not isinstance(self.software_data, dict):
            raise ValueError("config/software.json 必须是字典格式")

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
        normalized_index: Union[int, str] = index
        if index != "test":
            normalized_index = int(index)

        for item in self.config_data:
            if item.get("index") == normalized_index:
                return copy.deepcopy(item)
        raise KeyError(f"未找到索引为 {index} 的构建配置")

    def get_device_build_params(self, index: Union[int, str], device: str) -> Dict[str, Any]:
        build_config = self.get_config(index)
        build_config["softwares"] = [
            device if item == "device_place" else item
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
