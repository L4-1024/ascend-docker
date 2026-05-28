# 使用说明指南

## 1. 镜像获取

当前工程的最终发布镜像由第 10 层 `ascend-latest` 生成，镜像名格式为：

```text
swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-{device}-ubuntu:{tag}
```

`device` 支持 `a2`、`a3`、`a5`，默认发布标签来自 `config/artifacts/global-config.json` 的 `GLOBAL_TAG`，当前默认值是 `v4.0`。普通构建只发布版本标签；`latest` 需要通过 `./build.sh release` 显式发布。

```bash
tag=v4.0

docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:${tag}
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:${tag}
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a5-ubuntu:${tag}
```

指定平台时使用 Docker 平台名：

```bash
docker pull --platform=linux/amd64 swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:${tag}
docker pull --platform=linux/arm64 swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:${tag}
```

## 2. 容器运行

根据宿主机设备类型选择对应镜像。A2 示例：

```bash
tag=v4.0

docker run -it --rm --name ascend-a2 \
  --device=/dev/davinci0 \
  --device=/dev/davinci_manager \
  --device=/dev/devmm_svm \
  --device=/dev/hisi_hdc \
  -v /host/models:/models \
  swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:${tag} bash
```

A3/A5 只需要把镜像名替换为 `ascend-a3-ubuntu:${tag}` 或 `ascend-a5-ubuntu:${tag}`。需要服务化端口或 host 网络时按 Docker 原生命令追加 `-p` 或 `--network=host`。

## 3. 环境管理

镜像内主要 conda 环境：

| 环境 | 用途 |
| --- | --- |
| `ascend-torch` | CANN、CPU PyTorch、torch_npu、通用 NPU Python 依赖 |
| `ascend-mind` | MindIE、MindSpeed、MindSpeed-MM 训练/框架依赖 |
| `ascend-infer` | vLLM、vLLM Ascend、SGLang、sgl-kernel-npu 推理依赖 |

```bash
conda activate ascend-torch
python -c "import torch, torch_npu; print(torch.__version__)"

conda activate ascend-mind
python -c "import mindspeed; print('ascend-mind ok')"

conda activate ascend-infer
python -c "import vllm, vllm_ascend, sglang; print('ascend-infer ok')"
```

最终发布层会在 `/opt/requirements/` 导出三个环境的 pip 安装包快照，便于核对镜像内容：

```bash
ls /opt/requirements/
sed -n '1,40p' /opt/requirements/ascend-infer.txt
```

## 4. 冒烟验证

第 10 层内置轻量验证入口：

```bash
# 默认检查 CANN、npu-smi、torch/torch_npu 导入、vLLM/vLLM Ascend 导入
ascend-container-smoke

# 无 NPU 的 CI 或镜像扫描场景，仅跳过需要可见设备的检查
ascend-container-smoke --skip-device

# 输出 JSON
ascend-container-smoke --json

# 执行全部轻量检查
ascend-container-smoke --checks all
```

`--skip-device` 是兼容无设备环境的模式，不代表硬件验证通过。真实设备验证仍应运行默认检查。

## 5. 模型运行

### run 入口

容器内提供 `run` 入口用于快速拉起已适配模型：

```bash
# 查询所有引擎的模型
run -l

# 查询指定引擎模型
run -e vllm -l

# 使用 vLLM 推理
run -e vllm MiMo-VL-7B-RL-2508

# 使用 SGLang 推理
run -e sglang wan2.2-1.3B
```

### 原生推理

```bash
conda activate ascend-infer

python -m vllm.entrypoints.api_server \
  --model ${MODEL_PATH} \
  --tensor-parallel-size 1 \
  --port 8000
```

```bash
conda activate ascend-infer

sglang generate \
  --model-path ${MODEL_PATH} \
  --prompt "a concise test prompt" \
  --output-path ${OUTPUT_FILE} \
  --save-output
```

### 原生 PyTorch NPU

```bash
conda activate ascend-torch
python your_model_script.py
```

## 6. 常用工具

MindStudio Insight / JupyterLab：

```bash
conda activate ascend-torch
jupyter lab --ip=0.0.0.0 --port=8888 --no-browser
```

ModelScope 下载示例：

```bash
conda activate ascend-infer
python - <<'PY'
from modelscope import snapshot_download
print(snapshot_download("model_name"))
PY
```

查看设备和环境：

```bash
npu-smi info
conda env list
python --version
pip list
```

## 7. 故障排查

- 容器看不到设备：确认 `--device=/dev/davinci*`、`/dev/davinci_manager`、`/dev/devmm_svm`、`/dev/hisi_hdc` 已挂载，宿主机驱动正常。
- `conda activate` 失败：先执行 `source /opt/mamba/etc/profile.d/conda.sh`，再激活目标环境。
- Python 包缺失：先检查当前环境是否正确，再查看 `/opt/requirements/ascend-*.txt` 和 `pip check` 输出。
- CANN 环境异常：运行 `source /usr/local/Ascend/ascend-toolkit/set_env.sh` 并检查 `/usr/local/Ascend/cann`、`/usr/local/Ascend/ascend-toolkit/latest`、`/usr/local/Ascend/nnal`。

## 8. 兼容性

| 镜像 | 设备 |
| --- | --- |
| `ascend-a2-ubuntu` | Ascend A2 / 910B |
| `ascend-a3-ubuntu` | Ascend A3 |
| `ascend-a5-ubuntu` | Ascend A5 / 950 |

| 维度 | 当前默认 |
| --- | --- |
| 架构 | `linux/amd64`, `linux/arm64` |
| OS | Ubuntu 24.04 |
| Python | 3.13 |
| CANN | 9.0.0 |
| PyTorch | 2.11.0 CPU wheel |
| torch_npu | 2.11.0rc3 |
| vLLM | 0.19.1 |
| SGLang | 0.5.11 |
