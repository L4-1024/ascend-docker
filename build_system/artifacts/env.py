#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Environment variable resolution utilities."""
import os
import re


def resolve_env_var(value):
    """Resolve ${VAR:-default} and $VAR patterns in a string."""
    if not isinstance(value, str):
        return value
    pattern = r'\$\{([^}:]+)(?::-([^}]*))?\}'
    def _replace(match):
        var_name = match.group(1)
        default = match.group(2) if match.group(2) is not None else match.group(0)
        return os.environ.get(var_name, default)
    result = re.sub(pattern, _replace, value)
    result = re.sub(r'\$([A-Za-z_][A-Za-z0-9_]*)', lambda m: os.environ.get(m.group(1), m.group(0)), result)
    return result


def resolve_metadata_env(value):
    """Resolve environment variables in metadata strings."""
    return resolve_env_var(value)
