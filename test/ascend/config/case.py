import json
import os
from typing import Optional
from dataclasses import dataclass
from ascend.globals import BASE_DIR

@dataclass
class Config:
    case: str
    case_type: str
    env: str
    script: str
    model_path: str
    output_file: Optional[str] = None

def load_config(engine: str):
    """从 case.json 加载配置，返回数组"""
    config_path = os.path.join(BASE_DIR, f'examples/{engine}/case.json')
    with open(config_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    # 将每个配置项映射为 Config 类型
    return [Config(**item) for item in data]