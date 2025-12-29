#!/usr/bin/env python3
"""
一键「启动 vLLM + 调用接口 + 验证结果」
"""
import os
import sys
import json
import time
import signal
import requests
import subprocess
from typing import List
from dataclasses import dataclass
from pydantic import BaseModel,Field
from openai import OpenAI
from openai.types.chat import ChatCompletionMessageParam

from ascend.globals import abs_path, GLOBAL_CONFIG, BASE_DIR
from ascend.config.case import load_config
from ascend.runner.base import Runner

@dataclass
class Server(BaseModel):
    served_model_name: str = Field(alias="served-model-name")
    port: int
    tensor_parallel_size: int = Field(alias="tensor-parallel-size")
    dtype: str 

@dataclass
class Client(BaseModel):
    server_timeout: int = Field(alias="server-timeout")

@dataclass
class Body(BaseModel):
    messages: List[ChatCompletionMessageParam]
    temperature: float = 0.7
    top_p: float = 0.95
    max_tokens: int = 2048
    stream: bool = False

@dataclass
class ModelConfig(BaseModel):
    env: dict
    server: Server
    client: Client
    body: Body


class VllmRunner(Runner):
    def __init__(self):
        super().__init__('vllm')
    
    def load_model_config(self, config_path: str) -> ModelConfig:
        # 1. 读取JSON文件为字典
        with open(abs_path(config_path), "r", encoding="utf-8") as f:
            json_dict = json.load(f)
        
        # 2. 自动映射字典到ModelConfig模型（pydantic自动解析嵌套结构）
        model_config = ModelConfig.model_validate(json_dict)
        # 或使用 model_validate 方法（更规范，支持更多参数）
        return model_config
        
    def wait_until_ready_port(self, api_root: str, timeout: int = 120):
        """轮询 /v1/models 直到 ready(指定端口)"""
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if requests.get(f"{api_root}/models", timeout=3).status_code == 200:
                    return True
            except Exception:
                pass
            time.sleep(2)
        return False

    def test_chat(self, api_root: str, model_name: str, body: Body):
        client = OpenAI(api_key="dummy", base_url=api_root)
        print(">>> test_chat 请求：", body)
        rsp = client.chat.completions.create(
            model= model_name,
            messages=body.messages,
            max_tokens=body.max_tokens,
            temperature=body.temperature,
            top_p=body.top_p,
            stream=body.stream,
        )
        if rsp.choices and rsp.choices[0].message and rsp.choices[0].message.content:
            ans = rsp.choices[0].message.content
            print("<<< 返回：", repr(ans))
        else:
            print(f"❌ error模型返回格式异常: {rsp}")

    def run(self, case_val):
        case_config = self.get_config_by_case(case_val)
        if case_config:
            model_config = self.load_model_config(abs_path(case_config.script))
            model_path = os.path.join(GLOBAL_CONFIG.models, case_config.model_path)
            # 构造完整的 shell 命令
            # env = f'source /opt/mamba/bin/activate {case_config.env}'
            # env_exports = " && ".join([f"export {k}={v}" for k, v in model_config.env.items()])
            custom_env = os.environ.copy()
            custom_env.update(model_config.env)

            # env_exports = [f"{k}={v}" for k, v in model_config.env.items()]
            vllm_config = [item for k, v in model_config.server.__dict__.items() for item in (f"--{k}", str(v))]

            print(f"✅ 模型 {model_config.server.served_model_name} 启动配置: {vllm_config}")   

            # exec_str = f"bash -c '{env} && {env_exports} && vllm serve {model_path} {vllm_config}'"
            vllm_start = [f"/opt/mamba/envs/{case_config.env}/bin/python", "-m", "vllm.entrypoints.openai.api_server", 
                        "--model", model_path]
            exec_args =  vllm_start + vllm_config
            print(f'✅ Running command: {exec_args}')

            proc = subprocess.Popen(exec_args)
            api_root = f"http://localhost:{model_config.server.port}/v1"    
            if not self.wait_until_ready_port(api_root, timeout=model_config.client.server_timeout):
                proc.kill()
                sys.exit(f"❌error vLLM 启动失败或等待超时(端口 {model_config.server.port})")

            try:
                self.test_chat(api_root, model_config.server.served_model_name, model_config.body)
                print(f"✅ 模型 {model_config.server.served_model_name} 验证通过")
            except Exception as e:
                print(f"❌error 模型 {model_config.server.served_model_name} 验证失败：{e}")
            finally:
                print(f">>> 开始关闭模型 {model_config.server.served_model_name} 服务")
                proc.terminate()
                proc.wait()
                print(f">>> 模型 {model_config.server.served_model_name} 服务已关闭")

    