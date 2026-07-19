#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Config file loading helpers."""
import json
import os
import re
from typing import Any, Dict, List


LAYER_FILES = {
    "common": "layers/layers-common.json",
    "gpu": "layers/layers-gpu.json",
    "npu": "layers/layers-npu.json",
}


def replace_env_variables(content: str) -> str:
    """Replace ${VAR:-default}, ${VAR}, and $VAR tokens in JSON text."""
    pattern = r'\$\{([^:-]+)(?::-([^}]+))?\}'

    def replace_var(match):
        var_name = match.group(1)
        default_value = match.group(2) if match.group(2) else match.group(0)
        return os.environ.get(var_name, default_value)

    content = re.sub(pattern, replace_var, content)
    return re.sub(r'\$(\w+)', lambda m: os.environ.get(m.group(1), m.group(0)), content)


def load_json_file(file_path: str, resolve_env: bool = False) -> Any:
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()
    if resolve_env:
        content = replace_env_variables(content)
    return json.loads(content)


def deep_merge_json_objects(base: Dict[str, Any], update: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively merge JSON objects without mutating input dictionaries."""
    merged = dict(base)
    for key, value in update.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = deep_merge_json_objects(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_json_object_with_includes(file_path: str, resolve_env: bool = False) -> Dict[str, Any]:
    """Load a JSON object and deep-merge optional include files relative to it."""
    entry = load_json_file(file_path, resolve_env=resolve_env)
    if not isinstance(entry, dict):
        raise ValueError(f"{file_path} 必须是字典格式")
    if "include" not in entry:
        return entry

    merged: Dict[str, Any] = {}
    base_dir = os.path.dirname(file_path)
    for include_file in entry["include"]:
        include_path = os.path.join(base_dir, include_file)
        include_data = load_json_file(include_path, resolve_env=resolve_env)
        if not isinstance(include_data, dict):
            raise ValueError(f"{include_file} 必须是字典格式")
        merged = deep_merge_json_objects(merged, include_data)

    for key, value in entry.items():
        if key != "include":
            merged = deep_merge_json_objects(merged, {key: value})
    return merged


def _load_layer_file(project_root: str, layer_file: str, resolve_env: bool = False) -> List[dict]:
    """Load one config/layers JSON file."""
    file_path = os.path.join(project_root, "config", layer_file)
    data = load_json_file(file_path, resolve_env=resolve_env)
    if not isinstance(data, list):
        raise ValueError(f"config/{layer_file} 必须是列表格式")
    return data


def _final_layer_for_type(layers: List[dict], layer_type: str) -> List[int]:
    """Return final layer indexes for one build scenario."""
    typed_layers = [layer for layer in layers if layer.get("type") == layer_type]
    release_layers = [layer for layer in typed_layers if layer.get("release_image", False)]
    candidates = release_layers or typed_layers
    if not candidates:
        return []
    max_index = max(int(layer["index"]) for layer in candidates)
    return [max_index]


def load_build_config(project_root: str, resolve_env: bool = False) -> Dict[str, Any]:
    """Return a derived build graph from config/layers without reading config/config.json."""
    layers = load_config_data(project_root, resolve_env=resolve_env)
    return {
        "layers": {"scenarios": dict(LAYER_FILES)},
        "targets": {
            "gpu": {"final_layers": _final_layer_for_type(layers, "gpu")},
            "npu": {"final_layers": _final_layer_for_type(layers, "npu")},
        },
    }


def load_config_data(project_root: str, resolve_env: bool = False) -> List[dict]:
    """Load build layer definitions from config/layers by scenario split."""
    config_data: List[dict] = []
    for layer_file in LAYER_FILES.values():
        config_data.extend(_load_layer_file(project_root, layer_file, resolve_env=resolve_env))

    return config_data
