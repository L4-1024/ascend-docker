import sys
from ascend.runner.base import Runner
from ascend.runner.torch import TorchRunner
from ascend.runner.vllm import VllmRunner
from ascend.runner.sglang import SGLangRunner

def getRunner(engine: str):
    if engine == 'torch':
        return TorchRunner()
    elif engine == 'vllm':
        return VllmRunner()
    elif engine == 'sglang':
        return SGLangRunner()
    else:
        raise ValueError(f"Unknown engine: {engine}")

if __name__ == "__main__":
    args = {}
    for arg in sys.argv[1:]:
        if '=' in arg:
            k, v = arg.split('=', 1)
            args[k] = v
    engine = args.get('engine')
    case = args.get('case')

    getRunner(engine).run(case)
