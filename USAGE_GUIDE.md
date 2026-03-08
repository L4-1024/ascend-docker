# 使用说明指南

## 1. 镜像获取

### 1.1 拉取镜像

#### 1.1.1 最新版本

最新版本自适应架构，`latest` 版本会指向最新的容器镜像版本，同时支持 x86_64 和 aarch64 架构：

**A2 镜像（推荐）**
```bash
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest
```

**A3 镜像（推荐）**
```bash
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:latest
```

#### 1.1.2 指定版本

```bash
tag=v3.1  ## 替换为实际的版本

# A2 镜像
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:{tag}

# A3 镜像
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:{tag}
```

#### 1.1.3 指定架构

**ARM64 平台**
```bash
docker pull --platform=arm64 swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:{tag}
docker pull --platform=arm64 swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:{tag}
```

**AMD64 平台**
```bash
docker pull --platform=amd64 swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:{tag}
docker pull --platform=amd64 swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:{tag}
```

## 2. 容器运行

### 2.1 基本运行

```bash
# 运行 A2 镜像
docker run -it --name ascend-container \
  --device=/dev/davinci0 \
  --device=/dev/davinci_manager \
  --device=/dev/devmm_svm \
  --device=/dev/hisi_hdc \
  swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest bash

# 运行 A3 镜像
docker run -it --name ascend-container \
  --device=/dev/davinci0 \
  --device=/dev/davinci_manager \
  --device=/dev/devmm_svm \
  --device=/dev/hisi_hdc \
  swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:latest bash
```

### 2.2 挂载目录

```bash
docker run -it --name ascend-container \
  --device=/dev/davinci0 \
  --device=/dev/davinci_manager \
  --device=/dev/devmm_svm \
  --device=/dev/hisi_hdc \
  -v /host/path:/container/path \
  swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest bash
```

### 2.3 端口映射

```bash
docker run -it --name ascend-container \
  --device=/dev/davinci0 \
  --device=/dev/davinci_manager \
  --device=/dev/devmm_svm \
  --device=/dev/hisi_hdc \
  -p 8080:8080 \
  swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest bash
```

## 3. 环境管理

### 3.1 激活环境

容器中提供了多个 conda 环境，可根据需要激活：

```bash
# 激活 ascend-torch 环境
conda activate ascend-torch

# 激活 ascend-mind 环境
conda activate ascend-mind

# 激活 ascend-infer 环境
conda activate ascend-infer
```

### 3.2 环境验证

```bash
# 验证 torch_npu 环境
python -c "import torch; import torch_npu; print('Torch NPU environment check passed')"

# 验证 mindspore 环境
python -c "import mindspore; print('MindSpore environment check passed')"

# 验证 vllm 环境
python -c "import vllm; print('VLLM environment check passed')"

# 验证 sglang 环境
python -c "import sglang; print('SGLang environment check passed')"
```

## 4. 模型运行

### 4.1 run-model 方式（推荐）

在容器任何位置执行如下的命令，来进行模型的推理和训练：

```bash
usage: main.py [-h] [-e ENGINE] [-b] [-s] [-m [MULTI_ENGINE_TEST ...]] [-f] [-r] [-p RESUME_FILE] [-l] [case_spec]

昇腾快速拉起推理和训练

positional arguments:
  case_spec             模型序号或名称，通过 run -e ${engine} 查询可用模型

options:
  -h, --help            show this help message and exit
  -e ENGINE, --engine ENGINE
                        引擎名称, 可选值: torch, vllm, sglang, mindie-sd, mindie-llm, mindspeed-mm
  -b, --batch           是否开启全量运行
  -s, --server          服务端的方式启动,当前支持sglang和vllm, 通过 run -e ${engine} 查询具体的模型
  -m [MULTI_ENGINE_TEST ...], --multi-engine-test [MULTI_ENGINE_TEST ...]
                        跨引擎全量模型测试，优先级最高，可指定引擎列表，不指定则默认全量引擎，启用后其他参数均不生效
  -f, --fast-validation
                        开启快速验证模式，使用dummy模型和减少推理步骤以加快测试速度
  -r, --resume          启用断点续跑功能，从上次中断的位置继续运行测试
  -p RESUME_FILE, --resume-file RESUME_FILE
                        指定断点续跑状态文件路径
  -l, --list            查询所有引擎的所有模型，或者指定引擎的模型
```

#### 4.1.1 示例：使用 vllm 引擎推理 MiMo-VL-7B-RL-2508 模型

```bash
run -e vllm MiMo-VL-7B-RL-2508
```

#### 4.1.2 示例：使用 sglang 引擎推理 wan2.2-1.3B 模型

```bash
run -e sglang wan2.2-1.3B
```

#### 4.1.3 示例：查询可用模型

```bash
# 查询所有引擎的所有模型
run -l

# 查询指定引擎的模型
run -e vllm -l
```

### 4.2 原生方式运行

#### 4.2.1 基于 sglang 推理 diffusion 类型的模型

```bash
# 激活环境
conda activate ascend-infer

# 显示配置模型的路径和输出路径
model_path=${MODEL_PATH}
output_file=${OUTPUT_FILE}

sglang generate --model-path ${model_path} \
    --text-encoder-cpu-offload=false --image-encoder-cpu-offload=false --pin-cpu-memory \
    --prompt "a curious raccoon peers through a vibrant field of yellow sunflowers, its eyes wide with interest." \
    --output-path ${output_file} \
    --save-output
```

#### 4.2.2 基于 vllm 运行大语言模型

```bash
# 激活环境
conda activate ascend-infer

# 启动 vllm 服务
python -m vllm.entrypoints.api_server \
    --model ${MODEL_PATH} \
    --tensor-parallel-size 1 \
    --port 8000
```

#### 4.2.3 基于 torch_npu 运行模型

```bash
# 激活环境
conda activate ascend-torch

# 运行模型
python your_model_script.py
```

## 5. 常用工具

### 5.1 性能分析工具

#### 5.1.1 MindStudio Insight

```bash
# 激活环境
conda activate ascend-torch

# 启动 Jupyter Lab
jupyter lab --ip=0.0.0.0 --port=8888 --no-browser
```

然后在浏览器中访问 `http://localhost:8888`，使用 MindStudio Insight 插件进行性能分析。

### 5.2 模型下载工具

#### 5.2.1 ModelScope 模型下载

```bash
# 激活环境
conda activate ascend-infer

# 下载模型
from modelscope import snapshot_download
model_dir = snapshot_download('model_name')
```

### 5.3 日志管理

#### 5.3.1 查看系统日志

```bash
# 查看容器日志
docker logs ascend-container

# 查看系统日志
tail -f /var/log/syslog
```

#### 5.3.2 查看 Ascend 日志

```bash
# 查看 Ascend 驱动日志
tail -f /var/log/ascend_seclog/ascend_driver.log

# 查看 Ascend 运行时日志
tail -f /var/log/ascend_seclog/ascend_runtime.log
```

## 6. 常见问题

### 6.1 设备访问问题

**问题**：容器无法访问昇腾设备

**解决方案**：
- 确保在运行容器时正确挂载了设备
- 检查设备权限
- 确保宿主机器上的昇腾驱动已正确安装

### 6.2 环境激活问题

**问题**：无法激活 conda 环境

**解决方案**：
- 确保 conda 已正确安装
- 检查环境变量配置
- 尝试使用 `source /opt/mamba/etc/profile.d/conda.sh` 初始化 conda

### 6.3 模型运行问题

**问题**：模型运行失败

**解决方案**：
- 检查模型路径是否正确
- 确保模型支持当前设备类型
- 检查依赖是否安装完整
- 查看详细日志定位问题

### 6.4 性能问题

**问题**：模型运行性能不佳

**解决方案**：
- 调整批量大小
- 优化模型配置
- 使用性能分析工具定位瓶颈
- 确保使用了正确的设备类型

## 7. 最佳实践

### 7.1 模型部署

1. **选择合适的镜像**：根据模型类型选择合适的镜像
2. **优化容器配置**：合理配置容器资源
3. **使用服务化部署**：对于生产环境，使用服务化部署方式
4. **监控和日志**：配置监控和日志系统

### 7.2 模型训练

1. **数据准备**：提前准备好训练数据
2. **分布式训练**：对于大模型，使用分布式训练
3. ** checkpoint 管理**：定期保存 checkpoint
4. **训练监控**：监控训练过程和性能

### 7.3 模型推理

1. **模型优化**：对模型进行优化，提高推理速度
2. **批处理**：使用批处理提高 throughput
3. **缓存优化**：合理使用缓存
4. **服务优化**：优化服务配置，提高响应速度

## 8. 故障排查

### 8.1 查看容器状态

```bash
# 查看容器状态
docker ps -a

# 查看容器详细信息
docker inspect ascend-container
```

### 8.2 查看环境信息

```bash
# 查看系统信息
uname -a

# 查看昇腾设备信息
npu-smi info

# 查看 CUDA 信息
nvcc --version
```

### 8.3 查看依赖信息

```bash
# 查看 Python 版本
python --version

# 查看已安装的包
pip list

# 查看 conda 环境
conda env list
```

### 8.4 查看日志

```bash
# 查看容器日志
docker logs ascend-container

# 查看应用日志
cat /var/log/your_application.log
```

## 9. 高级配置

### 9.1 环境变量配置

容器中可以通过环境变量调整行为：

```bash
docker run -it --name ascend-container \
  --device=/dev/davinci0 \
  --device=/dev/davinci_manager \
  --device=/dev/devmm_svm \
  --device=/dev/hisi_hdc \
  -e ASCEND_DEVICE_ID=0 \
  -e ASCEND_HOME=/usr/local/Ascend \
  swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest bash
```

### 9.2 资源限制

```bash
docker run -it --name ascend-container \
  --device=/dev/davinci0 \
  --device=/dev/davinci_manager \
  --device=/dev/devmm_svm \
  --device=/dev/hisi_hdc \
  --memory=64g \
  --cpus=8 \
  swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest bash
```

### 9.3 网络配置

```bash
docker run -it --name ascend-container \
  --device=/dev/davinci0 \
  --device=/dev/davinci_manager \
  --device=/dev/devmm_svm \
  --device=/dev/hisi_hdc \
  --network=host \
  swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest bash
```

## 10. 版本兼容性

### 10.1 硬件兼容性

| 镜像版本 | 支持的硬件 |
|---------|------------|
| ascend-a2-ubuntu | 昇腾 A2 系列 |
| ascend-a3-ubuntu | 昇腾 A3 系列 |

### 10.2 软件兼容性

| 镜像版本 | 支持的软件版本 |
|---------|----------------|
| v3.1 | transformers:4.57.6, sglang:0.5.9, vllm:0.14.1 |
| v3.0 | transformers:5.2.0, sglang:0.5.9, vllm:0.14.1 |

### 10.3 架构兼容性

- **x86_64**：支持 Intel/AMD 架构
- **aarch64**：支持 ARM 架构
