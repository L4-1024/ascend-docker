<div align="center">

# 昇腾 Docker 镜像仓库
<span style="color: blue;">**易用性和性能是本项目的主要目标，让昇腾没有难跑的模型。**</span>

<br/>
围绕昇腾已支持的模型，提供开箱即用、一站式、可复现、可持续演进的昇腾容器镜像能力。
<br/>
<br/>

**<span style="color: red;">获取支持的模型列表</span>**    [supported-model](https://gitcode.com/Ascend-SACT/ascend-test/blob/main/reports/total-report.md) 
<br/>
**<span style="color: red;">获取镜像版本-灵镜</span>**    [supported-image](supported-image.md)

</div>

## 目录导航

- [快速开始](#快速开始) - 一键拉取镜像
- [支持的环境](#支持的环境) - 四种容器环境介绍
- [镜像版本](#镜像版本) - 版本管理与更新日志
- [开发者构建](#开发者构建) - 本地构建镜像
- [目录结构](#目录结构) - 项目代码结构
- [容器使用](#容器使用) - 模型推理与训练

***

## 快速开始

### 拉取最新镜像

```bash
# A2 设备镜像
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest

# A3 设备镜像
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:latest
```

### 指定版本

```bash
# 替换 v3.2 为实际版本号
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v3.2
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:v3.2
```

### 指定架构

```bash
# ARM64 架构
docker pull --platform=arm64 swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest

# AMD64 架构
docker pull --platform=amd64 swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest
```

> 完整版本列表请查看 [supported-image](supported-image.md)

***

## 支持的环境

本项目提供四种容器环境隔离，分别对应不同场景：

| 环境             | 场景            | 关键软件              |
| -------------- | ------------- | ----------------- |
| `ascend-torch` | 原生 PyTorch 场景 | PyTorch, CANN     |
| `ascend-mind`  | 昇腾自研训练框架   | MindSpeed, MindIE |
| `ascend-infer` | 昇腾大模型推理     | vLLM, SGLang      |
| `ascend-agent` | 智能体应用场景     | OpenClaw, OpenCode, ClaudeCode|

### 架构层次

```mermaid
flowchart TD
    subgraph L1["硬件层"]
        HW["Ascend A2/A3"]
    end
    subgraph L2["系统层"]
        OS["Ubuntu (amd64/arm64)"]
    end
    subgraph L3["基础软件"]
        CANN["CANN"]
        PY["Python"]
    end
    subgraph L4["框架层"]
        TORCH["ascend-torch"]
    end
    subgraph L5["核心组件"]
        MIND["ascend-mind"]
        INFER["ascend-infer"]
    end
    subgraph L6["应用层"]
        AGENT["ascend-agent"]
    end

    HW --> OS --> CANN --> PY --> TORCH
    TORCH --> MIND
    TORCH --> INFER
    TORCH --> AGENT
    MIND --> AGENT
    INFER --> AGENT
```

***

## 镜像版本

### 最新版本 v3.3 (预计2026.03.25)

- 支持 ascend-agent 能力
- CANN: 8.5.1
- OpenClaw: 2026.3.13
- 支持 ModelArts 平台运行
- 新增 ascend-agent 镜像（7号镜像）

### 版本历史

| 版本   | 日期         | 更新内容                                        |
| ---- | ---------- | ------------------------------------------- |
| v3.2 | 2026.03.12 | ascend-agent 能力，OpenClaw:2026.3.2           |
| v3.1 | 2026.02.26 | A3 镜像支持，transformers:4.57.6，sglang:0.5.9    |
| v3.0 | 2026.02.26 | transformers:5.2.0，sglang:0.5.9，vllm:0.14.1 |
| v2.0 | 2026.01.29 | MOVA 多模态音视频生成模型支持                           |
| v1.0 | 2025.12.27 | 首次发布，支持 20+ 大模型                             |

### RoadMap

- [ ] CANN/Python/Ubuntu 版本能力协同开源社区
- [ ] 大批量支持昇腾自研 mind 系列训练框架
- [ ] CI/CD 流程自动化
- [ ] 支持 VERL 强化学习组件
- [ ] 扩展更多模型支持

***

## 开发者构建

### 前置条件

1. Docker 29.1.3 及以上版本
2. Docker Buildx 插件

```bash
# 安装 Docker（参考官方文档）
# https://docs.docker.com/engine/install/

# 验证安装
docker --version
```

### 配置多架构构建

```bash
# 注册多架构支持
docker run --rm --privileged tonistiigi/binfmt --install all

# 创建 Buildx 实例
docker buildx create \
  --name multi-arch-builder \
  --driver docker-container \
  --driver-opt "env.BUILDKIT_PROGRESS=plain" \
  --platform linux/amd64 \
  --use

# 初始化构建环境
docker buildx inspect multi-arch-builder --bootstrap
```

### 构建命令

```bash
# 克隆项目
git clone https://gitcode.com/Ascend-SACT/ascend-docker.git
cd ascend-docker

# 查看帮助
./build.sh --help

# 构建示例
            
./build.sh npu                            # 构建 npu 镜像 (多架构)
./build.sh --device a2 npu                # 仅构建 A2 设备镜像
./build.sh --device a3 npu                # 仅构建 A3 设备镜像
./build.sh --arch amd64 test              # 构建 test 镜像 (amd64)
```

### 构建参数说明

| 参数               | 说明      | 可选值          |
| ---------------- | ------- | ------------ |
| `-a, --arch`     | 目标架构    | amd64, arm64 |
| `-d, --device`   | 设备类型    | a2, a3, all  |
| `-p, --parallel` | 并行构建    | -            |
| `--no-parallel`  | 串行构建    | -            |
| `-w, --workers`  | 并行工作线程数 | 默认 2         |

### 构建目标

| 目标     | 说明                      |
| ------ | ----------------------- |
| `1`    | Ubuntu 基础镜像             |
| `2`    | Python 环境               |
| `3`    | CUDA 环境                 |
| `4`    | CANN 环境 + ascend-torch  |
| `5`    | ascend-mind 环境          |
| `6`    | ascend-infer 环境         |
| `7`    | ascend-agent 环境         |
| `test` | 测试镜像                    |
| `npu`  | 全部 npu 镜像 (1,2,4,5,6,7) |

***

## 目录结构

```
ascend-docker/
├── build.sh                    # 构建入口脚本
├── config/                     # 配置文件
│   ├── config.json            # 构建配置
│   └── software.json          # 软件版本配置
├── dockerfiles/               # Dockerfile
│   ├── 1-ubuntu.dockerfile
│   ├── 2-python.dockerfile
│   ├── 3-torch-cuda.dockerfile
│   ├── 4-ascend-torch.dockerfile
│   ├── 5-ascend-mind.dockerfile
│   ├── 6-ascend-infer.dockerfile
│   └── 7-ascend-agent.dockerfile
├── scripts/                   # 构建脚本
│   ├── build.py              # 主构建脚本
│   ├── tools.py              # 工具函数
│   ├── parallel_builder.py   # 并行构建
│   ├── multi_device_builder.py
│   ├── dependency_manager.py
│   └── config_manager.py
├── requirements/              # 依赖文件
├── test/                      # 测试用例
└── assets/                    # 资源文件
```

***

## 容器使用

### 方式一：run 命令（推荐）

```bash
# 查看引擎可用模型
run -e vllm -l

# 运行模型推理
run -e vllm MiMo-VL-7B-RL-2508
```

### 方式二：原生运行

```bash
# 激活环境
conda activate ascend-torch   # 或 ascend-mind, ascend-infer

# 运行推理（如 SGLang）
sglang generate --model-path <model_path> --prompt "your prompt"
```

***

## 相关项目

| 项目                                                                                               | 说明      |
| ------------------------------------------------------------------------------------------------ | ------- |
| [ascend-docker](https://gitcode.com/Ascend-SACT/ascend-docker)                                   | 容器镜像构建工具  |
| [ascend-test](https://gitcode.com/Ascend-SACT/ascend-test)                                       | 镜像配套模型测试验证工具  |
| [supported-model](https://gitcode.com/Ascend-SACT/ascend-test/blob/main/reports/total-report.md) | 支持的模型清单列表 |

***

## 免责说明

本代码仓提供示例镜像构建脚本和 Dockerfile，仅供开发者参考学习。当前内容不建议直接用于生产环境，使用者需结合各自场景识别潜在风险。联系我们：<lileliao@foxmail.com>

***

## 常见问题

详见 [FAQ.md](FAQ.md)
