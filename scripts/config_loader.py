#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Config file loading helpers."""
import json
import os
import re
from typing import Any, List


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


def load_config_data(project_root: str, resolve_env: bool = False) -> List[dict]:
    """Load config/config.json, resolving optional include files into one layer list."""
    config_dir = os.path.join(project_root, "config")
    entry_path = os.path.join(config_dir, "config.json")
    entry = load_json_file(entry_path, resolve_env=resolve_env)

    if isinstance(entry, list):
        return entry

    if not isinstance(entry, dict) or "include" not in entry:
        raise ValueError("config/config.json 必须是列表，或包含 include 字段的对象")

    config_data: List[dict] = []
    for include_file in entry["include"]:
        include_path = os.path.join(config_dir, include_file)
        include_data = load_json_file(include_path, resolve_env=resolve_env)
        if not isinstance(include_data, list):
            raise ValueError(f"{include_file} 必须是列表格式")
        config_data.extend(include_data)

    return config_data
