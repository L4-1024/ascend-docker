## 写在开始
本项目配套昇腾的容器镜像提供，围绕昇腾已支持的模型，提供开箱即用、一站式、可复现、可持续演进的昇腾容器镜像能力，以期给到用户/开发者更好的易用体验和性能体验。**易用性、性能是该仓库的主要目标排序原则，让昇腾没有难跑的模型。**


### 镜像支持的模型

[supported-model](https://gitcode.com/Ascend-SACT/ascend-test/blob/main/reports/total-report.md)


## 开箱即用的昇腾容器镜像

最新版本自适应架构, latest版本会指向最新的容器镜像版本，同时支持x86_64和aarch64架构： 

### A2镜像（推荐）
```bash
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest
```

### A3镜像（推荐）
```bash
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:latest
```

**容器镜像版本管理参考：** [supported-image](supported-image.md)

其他获取方式：
```bash
tag=v3.1  ## 替换为实际的版本

# A2镜像
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:{tag}

# A3镜像
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:{tag}

## 指定架构arm64平台拉取镜像
docker pull --platform=arm64 swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:{tag}
docker pull --platform=arm64 swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:{tag}

## 指定架构amd64平台拉取镜像
docker pull --platform=amd64 swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:{tag}
docker pull --platform=amd64 swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:{tag}
```

## 同时关注两个能力的构建：
1. **容器镜像的自动化构建[ascend-docker](https://github.com/ascend/ascend-docker)** ，提供产品最新昇腾软件版本的打包，覆盖本仓库描述的模型训练和推理的典型场景，方便用户/开发者快速上手昇腾做模型和应用创新。
2. **跑在该镜像上的大模型质量看护[ascend-test](https://gitcode.com/Ascend-SACT/ascend-test)**，提供自动化用例覆盖地图中模型清单[supported-model](https://gitcode.com/Ascend-SACT/ascend-test/blob/main/reports/total-report.md)，同时给到用户简单的快速上手昇腾跑模型的用例。

## 免责说明
本代码仓提供示例镜像构建脚本和Dockerfile用于给到开发者进行参考学习，当前提供内容不建议直接用于生产环境，使用者需要结合各自的客户场景，识别潜在的风险。
本仓的目的主要是围绕易用性和性能方面，提供昇腾上开箱即用和易用的大模型的配套软件能力支持。

## 最新版本进展
- [2026.03.12] 
   - 发布v3.2版本，支持ascend-agent能力，更新软件环境至CANN:8.5.1、OpenClaw:2026.3.2等
   - 支持ModelArts平台上运行
   - 新增ascend-agent镜像配置（7号镜像），集成openclaw智能体软件
   - 添加claude-code-router、efficient-ai-infrastructure等依赖
   - 优化构建系统，支持并行构建和多设备构建
   - 完善容器环境，添加SSH公钥配置、SII二进制文件等
- [2026.02.26] 发布v3.1版本，支持A3镜像构建，更新软件环境至transformers:4.57.6、sglang:0.5.9、vllm:0.14.1等
- [2026.02.26] 发布v3.0版本，更新软件环境至transformers:5.2.0、sglang:0.5.9、vllm:0.14.1等
- [2026.01.29] 支持昇腾首个多模态音视频一体生成模型MOVA的推理和训练，参考：[MOVA](https://github.com/OpenMOSS/MOVA/blob/feat/npu/ASCEND_SUPPORTS.md)
- [2026.01.29] 支持昇腾常用的精度工具tensorboard和性能分析[mindstudio insight juypter](https://www.hiascend.com/document/detail/zh/mindstudio/82RC1/GUI_baseddevelopmenttool/msascendinsightug/Insight_userguide_0130.html)插件集成，方便用户/开发者进行模型调试和性能分析
- [2026.01.08] 支持一键运行模型的modelscope模型自动下载和加载
- [2026.01.05] 支持amd64/arm64架构, 同时支持pull latest和指定tag版本
- [2025.12.27] 首次公开并且开源发布，支持综合性的镜像昇腾A2的构建以及配套的大模型推理用例，支持20+大模型场景

## RoadMap
[2026.03-2026.06] 
1. CANN/Python/Ubuntu版本能力协同开源社区[cann-container-image](https://github.com/Ascend/cann-container-image)
2. 大批量支持昇腾自研mind系列训练框架
3. 切换基于github/action 或者gitcode的CI/CD流程
4. 支持verl的强化学习组件
5. 扩展更多模型的支持和优化

## 整体项目介绍
容器镜像对外支持四种环境不同场景下的隔离运行：
- 昇腾自研训推软件栈：`ascend-mind`系列，包括mindspeed-mm、mindspeed、mindie等
- 昇腾开源推理软件栈：`ascend-infer`系列，包括mindspore、vllm等，当前最典型的应用场景
- 原生torch类软件栈：`ascend-torch`系列，包括多模态生成、小模型以及三方框架系列训推场景，基于原生pytorch使能
- 昇腾智能体软件栈：`ascend-agent`系列，包括openclaw、opencode等智能体软件，使能底层模型的推理和训练



```mermaid
flowchart TD
    %% 最底层：昇腾硬件
    subgraph "Layer 1: ascend A2/A3"
        AscendHardware["ascend A2/A3"]
    end

    %% 第二层：操作系统
    subgraph "Layer 2: ubuntu(amd64/arm64)"
        OperationSystem["ubuntu(amd64/arm64)"]
    end

    %% 第三层：基础软件栈
    subgraph "Layer 3: cann/python"
        CANN["CANN"]
        PY["python"]
    end

    %% 第四层：框架适配层
    subgraph "Layer 4: ascend-torch"
        AscendTorch["ascend-torch"]
    end

    %% 第五层：核心组件层
    subgraph "Layer 5: ascend-mind, ascend-infer"
        AscendMind["ascend-mind"]
        AscnedInfer["ascend-infer"]
    end

    %% 最顶层：代理服务
    subgraph "Layer 6: ascend-agent"
        AscendAgent["ascend-agent"]
    end

    %% 正确的依赖流向：底层支撑上层
    AscendHardware --> OperationSystem
    OperationSystem --> CANN
    CANN --> PY
    PY --> AscendTorch
    AscendTorch --> AscendMind
    AscendTorch --> AscnedInfer
    AscendTorch --> AscendAgent
    AscendMind --> AscendAgent
    AscnedInfer --> AscendAgent
```

### 容器使用
**run-model方式运行（推荐）**
在容器任何位置执行如下的命令，来进行模型的推理和训练。
整体使用说明参考：
```bash
sage: main.py [-h] [-e ENGINE] [-b] [-s] [-m [MULTI_ENGINE_TEST ...]] [-f] [-r] [-p RESUME_FILE]
               [-l]
               [case_spec]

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

``` bash
### 基于vllm引擎做MiMo-VL-7B-RL-2508模型推理

run -e vllm MiMo-VL-7B-RL-2508
```
对于预置模型参考上述命令说明`run -e ${engine}`进行查询, 扩展的模型参考[ascend-test](https://gitcode.com/Ascend-SACT/ascend-test)社区协同共建。

**原生方式运行**
1. 切换到对应的conda环境，当前支持的环境有：`ascend-mind`、`ascend-infer`、`ascend-torch`
``` bash
conda activate ${env}
```
2. 基于对应的引擎原生运行模型
```bash
### 以sglang为例，推理diffusion类型的wan2.2-1.3B模型

### 显示配置模型的路径和输出路径
model_path=${MODEL_PATH}
output_file=${OUTPUT_FILE}

sglang generate --model-path ${model_path} \
    --text-encoder-cpu-offload=false --image-encoder-cpu-offload=false --pin-cpu-memory \
    --prompt "a curious raccoon peers through a vibrant field of yellow sunflowers, its eyes wide with interest." \
    --output-path ${output_file} \
    --save-output
```

## 工程代码结构

ascend-docker工程采用模块化设计，清晰组织了镜像构建的各个组件。以下是工程的主要目录结构：

```
ascend-docker/
├── README.md              # 项目说明文档
├── supported-image.md     # 支持的镜像版本说明
├── build.sh               # 构建脚本
├── FAQ.md                 # 常见问题解答
├── LICENSE                # 许可证文件
├── dockerfiles/           # Dockerfile文件目录
│   ├── 1-ubuntu.dockerfile        # 基础Ubuntu镜像
│   ├── 2-python.dockerfile        # Python环境
│   ├── 3-torch-cuda.dockerfile    # CUDA环境
│   ├── 4-ascend-torch.dockerfile  # Ascend Torch环境
│   ├── 5-ascend-mind.dockerfile   # Ascend Mind环境
│   ├── 6-ascend-infer.dockerfile  # Ascend推理环境
│   ├── 7-ascend-agent.dockerfile  # Ascend智能体环境
│   └── test.dockerfile            # 测试镜像
├── scripts/               # 构建脚本目录
│   ├── build.py                  # 主构建脚本
│   ├── tools.py                  # 工具脚本
│   ├── parallel_builder.py       # 并行构建脚本
│   ├── dependency_manager.py     # 依赖管理脚本
│   └── multi_device_builder.py   # 多设备构建脚本
├── config/                # 配置文件目录
│   ├── software.json             # 软件栈配置
│   └── config.json               # 构建配置
├── requirements/          # 依赖文件目录
│   ├── common.txt                # 通用依赖
│   ├── ascend-infer.txt          # 推理环境依赖
│   ├── ascend-mind.txt           # Mind环境依赖
│   ├── amd64.txt                 # AMD64架构依赖
│   └── exclude.txt               # 排除依赖
├── test/                  # 测试文件目录
│   ├── test_build_logic.py       # 构建逻辑测试
│   ├── test_multi_device.py      # 多设备测试
│   ├── test_log_separation.py    # 日志分离测试
│   ├── test_refactored_build.py  # 重构构建测试
│   └── README.md                 # 测试说明
└── assets/                # 资源文件目录
    └── image-arch.png            # 架构图
```

### 目录说明

1. **dockerfiles/**：包含不同阶段的Dockerfile，按照构建顺序编号，从基础Ubuntu镜像到完整的Ascend环境镜像。

2. **scripts/**：包含构建相关的脚本，其中：
   - `build.py`：主构建脚本，负责协调整个构建过程
   - `tools.py`：提供构建前的软件下载和缓存等工具能力
   - `parallel_builder.py`：支持并行构建，提高构建效率
   - `dependency_manager.py`：管理构建依赖
   - `multi_device_builder.py`：支持多设备类型的构建
   - `config_manager.py`：配置管理脚本

3. **config/**：包含配置文件，其中：
   - `software.json`：定义软件栈的名称和版本
   - `config.json`：定义构建不同层次镜像的依赖关系

4. **requirements/**：包含不同环境的依赖文件，用于安装必要的软件包。

5. **test/**：包含测试文件，用于验证构建过程的正确性。

6. **assets/**：包含项目所需的资源文件，如架构图等。

## 开发者镜像构建说明

遵循两个步骤即可构建最新的镜像：
1. 安装最新版本docker及docker buildx插件
2. 拉取本项目代码，源码特性开发，执行构建脚本

### 安装docker
根据自己的操作系统安装docker，参考[docker官方文档](https://docs.docker.com/engine/install/)
当前docker构建可以支持多架构镜像，包括amd64和arm64， 参考[华为云多架构镜像构建](https://support.huaweicloud.com/bestpractice-swr/swr_bestpractice_0033.html)

安装后查询docker的版本
```bash
docker --version

### 显示如下版本信息，建议docker使用29.1.3及以上版本
Docker version 29.1.3, build f52814d
```

构建前依赖环境的安装（当前提供ubuntu系统下的安装）
```bash
# 注册多架构支持，通过官方镜像自动配置 binfmt_misc，让系统识别并模拟多架构的可执行文件
docker run --rm --privileged tonistiigi/binfmt --install all

# 创建并启用 Buildx Builder实例，以x86下为例说明
docker buildx create \
  --name multi-arch-builder \
  --driver docker-container \
  --driver-opt "env.BUILDKIT_PROGRESS=plain" \
  --platform linux/amd64 \
  --use

## 配置arm64架构下的构建环境，x86机器需要与arm机器通过ssh互信远程访问
docker buildx create --append --name multi-arch-builder --driver docker-container --driver-opt "env.BUILDKIT_PROGRESS=plain" --platform linux/arm64 ssh://root@arm

## 初始化镜像构建环境
docker buildx inspect multi-arch-builder --bootstrap
```

### 执行构建脚本
拉取最新代码并且进入到项目根目录下
```bash
git clone https://gitcode.com/Ascend-SACT/ascend-docker.git && cd ascend-docker
```
整体项目目录包括docker的描述文件，以及构建代码。
- 入口是`build.sh`, 该脚本会根据用户指定的参数，来构建对应的docker镜像
- `software.json`是软件栈的描述文件，包括软件栈的名称，版本
- `config.json`是构建不同层次镜像的依赖描述文件

**构建说明**
```bash
用法: ./build.sh [选项] [构建目标...]

构建目标:
  1        ubuntu基础镜像
  2        叠加python镜像构建
  3        叠加cuda镜像构建
  4        叠加cann镜像构建，并提供ascend-torch环境
  5        叠加ascend mind系列软件镜像构建，并提供ascend-mind环境
  6        叠加ascend sglang/vllm等软件镜像构建，并提供ascend-infer环境
  7        叠加ascend openclaw等智能体软件构建，并提供ascend-agent环境
  test     测试镜像
  npu      构建npu相关镜像 [1,2,4,5,6,7]

选项:
  -a, --arch {amd64,arm64}    指定构建的目标架构，若不指定则使用默认多架构配置
  -d, --device {a2,a3,all}     指定设备类型，默认为 all（同时构建 a2 和 a3）
  -p, --parallel               启用并行构建模式（默认启用）
  --no-parallel                禁用并行构建模式，使用串行构建
  -w, --workers WORKERS        并行构建的最大工作线程数，默认为2
  -h, --help                   显示帮助信息并退出
```
镜像 1-7 参数说明, npu即表示1,2,4,5,6,7
- 1. ubuntu基础镜像
- 2. 叠加python镜像构建
- 3. 叠加cuda镜像构建
- 4. 叠加cann镜像构建，并提供`ascend-torch`环境
- 5. 叠加ascend mind系列软件镜像构建，并提供`ascend-mind`环境
- 6. 叠加ascend sglang/vllm等软件镜像构建，并提供`ascend-infer`环境
- 7. 叠加ascend openclaw等智能体软件构建，并提供`ascend-agent`环境

**构建示例：**
本地构建amd64架构下的test镜像, 如果宿主机是amd64则构建完成后docker image ls可以查看; 如果是arm64则需要在arm64架构下运行。
```bash
./build.sh --arch amd64 test
```

构建双架构(x86/arm64)镜像test, 并且推送SWR仓库；注：当前推送SWR仓库swr.cn-north-4.myhuaweicloud.com/ascend-sact)需要先认证，暂不开放。
```bash
./build.sh test
```

构建npu相关镜像（包括1,2,4,5,6,7）：
```bash
./build.sh npu
```

构建特定设备类型的镜像：
```bash
./build.sh --device a2 npu  # 构建A2设备的npu镜像
./build.sh --device a3 npu  # 构建A3设备的npu镜像
```