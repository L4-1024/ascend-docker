import os
import json
from dataclasses import dataclass

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

@dataclass
class GlobalConfig:
    models: str
    outputs: str

def get_global_config():
    config_path = os.path.join(BASE_DIR,  'examples/global_config.json')
    with open(config_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
        return GlobalConfig(**data)

GLOBAL_CONFIG = get_global_config()

def abs_path(path):
    if os.path.isabs(path):
        return path
    return f"{BASE_DIR}/{path}"
