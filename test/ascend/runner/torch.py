import os
from ascend.globals import abs_path, GLOBAL_CONFIG
from ascend.runner.base import Runner

class TorchRunner(Runner):
    def __init__(self):
        super().__init__('torch')
    
    def run(self, case_val):
        config = self.get_config_by_case(case_val)
        if config:
            output_file = abs_path(os.path.join(GLOBAL_CONFIG.outputs, "torch", config.output_file))
            os.makedirs(os.path.dirname(output_file), exist_ok=True)
            model_path = abs_path(os.path.join(GLOBAL_CONFIG.models, config.model_path))
            env = f'source /opt/mamba/bin/activate {config.env} && source {abs_path("bash/functions.sh")}'
            command = f'bash {abs_path(config.script)} --model_path={model_path} --output_file={output_file}'
            exec_str = f"bash -c '{env} && {command}'"
            print(f'Running command: {exec_str}')
            os.system(exec_str)