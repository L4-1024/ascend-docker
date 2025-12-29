import os
import json
import argparse
from typing import Optional
from dataclasses import dataclass
from pydantic import BaseModel
# from sglang.multimodal_gen import DiffGenerator

from ascend.globals import abs_path, GLOBAL_CONFIG
from ascend.runner.base import Runner

@dataclass
class Server(BaseModel):
    dit_cpu_offload: bool = True
    text_encoder_cpu_offload: bool = False
    image_encoder_cpu_offload: bool = False
    vae_cpu_offload: bool = True
    pin_cpu_memory: bool = True
    dp_size: int = 1
    tp_size: int = 1
    sp_degree: int = 1
    num_gpus: int = 1
    disable_autocast: bool = True
    model_path: Optional[str] = None

@dataclass
class Generator(BaseModel):
    prompt: str

@dataclass
class ModelConfig(BaseModel):
    env: dict
    server: Server
    generator: Generator

class SGLangRunner(Runner):
    def get_type(self):
        return 'sglang'

    def __init__(self):
        super().__init__(self.get_type())
    
    def run(self, case_val):
        config = self.get_config_by_case(case_val)
        if config:
            output_file = abs_path(os.path.join(GLOBAL_CONFIG.outputs, self.get_type(), config.output_file))
            os.makedirs(os.path.dirname(output_file), exist_ok=True)
            model_path = abs_path(os.path.join(GLOBAL_CONFIG.models, config.model_path))
            env = f'source /opt/mamba/bin/activate {config.env} && source {abs_path("bash/functions.sh")}'
            command = f'bash {abs_path(config.script)} --model_path={model_path} --output_file={output_file}'
            exec_str = f"bash -c '{env} && {command}'"
            print(f'Running command: {exec_str}')
            os.system(exec_str)
    
    # def load_model_config(self, config_path: str) -> ModelConfig:
    #     # 1. 读取JSON文件为字典
    #     with open(abs_path(config_path), "r", encoding="utf-8") as f:
    #         json_dict = json.load(f)
        
    #     # 2. 自动映射字典到ModelConfig模型（pydantic自动解析嵌套结构）
    #     model_config = ModelConfig.model_validate(json_dict)
    #     # 或使用 model_validate 方法（更规范，支持更多参数）
    #     return model_config

    # def diffusion_infer(self, case_config, server: Server, generator_config: Generator):
    #     # Create a diff generator from a pre-trained model
    #     model_path = abs_path(os.path.join(GLOBAL_CONFIG.models, case_config.model_path))
    #     server.model_path = model_path
    #     generator = DiffGenerator.from_pretrained(
    #         model_path= model_path,
    #         num_gpus=server.num_gpus,
    #         server_args= server.model_dump()
    #     )

    #     # Generate the video
    #     output_file = abs_path(os.path.join(GLOBAL_CONFIG.outputs, self.get_type(), case_config.output_file))
    #     video = generator.generate(
    #         generator_config.prompt,
    #         return_frames=True,  # Also return frames from this call (defaults to False)
    #         save_output=True,
    #         output_path=output_file  # Controls where videos are saved
    #     )

    # def run(self, case_val):
    #     case_config = self.get_config_by_case(case_val)
    #     if case_config:
    #         model_config = self.load_model_config(abs_path(case_config.script))
    #         model_path = os.path.join(GLOBAL_CONFIG.models, case_config.model_path)
    #         self.diffusion_infer(case_config, model_config.server, model_config.generator)
        