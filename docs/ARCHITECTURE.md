# 架构设计文档

## 1. 项目架构概述

ascend-docker 项目采用模块化、分层的架构设计，围绕昇腾硬件平台构建容器镜像。项目的核心目标是提供开箱即用、一站式、可复现、可持续演进的昇腾容器镜像能力。

### 1.1 架构层次

项目架构分为以下几个层次：

| 层次 | 名称 | 描述 | 对应文件 |
|------|------|------|----------|
| 1 | 基础层 | Ubuntu 操作系统 | dockerfiles/1-ubuntu.dockerfile |
| 2 | 环境层 | Python 环境 | dockerfiles/2-python.dockerfile |
| 3 | CUDA层 | CUDA PyTorch 环境 | dockerfiles/3-cuda-torch.dockerfile |
| 4 | 核心设备层 | Ascend Torch 环境，设备相关 NPU 构建起点 | dockerfiles/4-ascend-torch.dockerfile |
| 5 | 框架设备层 | Ascend Mind 环境 | dockerfiles/5-ascend-mind.dockerfile |
| 6 | Agent 工具设备层 | Ascend Agent 基础工具层 | dockerfiles/6-ascend-agent.dockerfile |
| 7 | Runtime 设备层 | Ascend runtime 基础层 | dockerfiles/7-ascend-runtime-base.dockerfile |
| 8 | 推理基线层 | Ascend Infer 推理环境 | dockerfiles/8-ascend-infer.dockerfile |
| 9 | Latest 补丁发布层 | latest 增量修补和最终发布镜像 | dockerfiles/9-ascend-latest.dockerfile |

### 1.2 整体架构图

![ascend-docker 多架构多设备构建架构](ascend-docker-architecture.svg)

这张图覆盖当前工程的主要能力：发起端配置解析、本地 `tmp/` 产物缓存、Docker Buildx / BuildKit 的 x86_64 与 arm64 分布式执行、共享 NPU 镜像层链路、A2/A3/A5 的设备 fanout、registry-backed cache，以及最终发布镜像。

### 1.3 多架构与多设备展开模型

工程同时维护两个正交维度：

- **架构维度**：Docker `TARGETARCH` 使用 `amd64` 和 `arm64`；工具层通过 `config/manifests/architecture.json` 映射到 CPU 名称 `x86_64` / `aarch64`。Node 归档名、Rust target 等软件专属架构命名归属到对应下载脚本。
- **设备维度**：`config/manifests/devices.json` 定义 `a2`、`a3`、`a5` 的 CANN ops 包名、SOC 版本、发布后缀和启用状态。

默认不指定 `--arch` 时，`build_system/planning/image.py` 生成：

```bash
docker buildx build --platform linux/amd64,linux/arm64 --push ...
```

指定 `--arch amd64` 或 `--arch arm64` 时，构建命令改为单架构 `--load`，用于本地开发验证。

设备展开由 `device_variant` 控制。当前 NPU 链路中：

- `1,2` 是跨 A2/A3/A5 共享层，最大化 OS、Python 基础缓存复用。
- `4,5,6,7,8,9` 带有 `device_variant`，会按 `a2`、`a3`、`a5` 分别生成构建计划和日志。设备分叉从 `4-ascend-torch` 开始；第 4 层准备并安装 device ops，不再保留单独的 ascend-device 层。
- 只有 `9-ascend-latest` 设置 `release_image` / `release_latest`，负责发布 `ascend-{device}-ubuntu:{tag}` 和 `latest`。

### 1.4 Buildx 与 COPY 数据流

分布式构建不是把 Dockerfile 每条命令通过 SSH 发到远端手动执行，而是由 Buildx 把构建请求交给 BuildKit builder，再由 builder 按 `--platform` 将子构建分配到对应节点。

关键数据流如下：

1. `build_system/cli/build.py` 加载配置，`build_system/artifacts/manager.py` 按 `prepare` 把 CANN、uv、rustup、Node、torch_npu、triton-ascend、源码构建 wheel 等产物准备到发起端 `tmp/`。
2. `build_system/planning/image.py` 生成 `docker buildx build` 命令，构建上下文为项目根目录。
3. BuildKit 根据 Dockerfile、`.dockerignore` 和上下文内容获取 `COPY` 所需文件。
4. `RUN` 在目标平台对应的 BuildKit 节点执行；`COPY tmp/...` 从传给 BuildKit 的 build context / content store 取文件并写入该节点的构建快照。
5. 多架构构建时，amd64 和 arm64 子构建分别消费 `tmp/<artifact>/amd64/` 和 `tmp/<artifact>/arm64/`。
6. `--push` 模式下，各平台镜像层和最终 manifest list 写入 SWR registry；registry cache 通过 `--cache-from/--cache-to` 复用。

因此，Dockerfile 中的 `COPY tmp/cann${CANN_VERSION}/...`、`COPY tmp/torch_npu/${TARGETARCH}/...`、`COPY tmp/cann${CANN_VERSION}/${CANN_PREFIX}*${PACKAGE_SUFFIX}` 都要求相关文件存在于发起构建机器的项目 build context 内。远端 ARM 节点本地存在同名文件并不会自动成为 `COPY` 输入。

## 2. 核心组件

### 2.1 构建系统

- **build_system/cli/build.py**：CLI 入口层，负责参数解析、目标展开和构建策略选择
- **build_system/core/context.py**：构建上下文层，集中管理项目路径、配置文件、软件清单缓存和由配置推导的目标组
- **build_system/planning/image.py**：镜像规划层，负责镜像命名、基础镜像解析、构建参数和 Docker 命令生成
- **build_system/execution/runner.py**：构建执行层，负责依赖预下载、构建元信息输出、Docker 命令执行和日志落盘
- **build_system/execution/parallel.py**：支持并行构建，提高构建效率
- **build_system/execution/multi_device.py**：支持多设备类型的构建
- **build_system/config/manager.py**：管理配置文件和环境变量
- **build_system/planning/dependencies.py**：管理构建依赖和设备专用分类，优先消费 `BuildContext`
- **build_system/artifacts/manager.py**：提供构建前的二进制下载、源码 wheel 构建、宿主机缓存和归一化路径能力

### 2.2 配置系统

- **config/layers/common.json / gpu.json / npu.json**：按 common/GPU/NPU 场景定义镜像层、依赖关系、设备差异标记和发布层；`gpu` / `npu` 公共目标由对应场景推导
- **config/manifests/architecture.json**：定义 Docker `TARGETARCH` 与 CPU 包名之间的通用架构映射
- **config/manifests/devices.json**：定义 NPU 设备、CANN ops 包名、SOC 版本、发布后缀和启用状态
- **config/artifacts/global-config.json**：构建产物全局配置；每层目录下的 `download.json`、`build.json` 由构建层配置自动发现加载

Artifact 到 Dockerfile 层的归属由 `config/artifacts/<layer>/download.json` 和 `build.json` 的文件位置表达。当前映射为：

| 层 | Dockerfile | prepare artifacts |
| --- | --- | --- |
| 1 | `1-ubuntu.dockerfile` | `uv`, `rustup`, `nodejs` |
| 2 | `2-python.dockerfile` | `miniforge` |
| 3 | `3-cuda-torch.dockerfile` | 无 |
| 4 | `4-ascend-torch.dockerfile` | `cann_common`, `cann_device_ops`, `torch`, `torchvision`, `torchaudio`, `diffusers`, `mindstudio_jupyter`, `torch_npu`, `onnxruntime_cann`, `torchvision_npu`, `torchcodec`, `yunchang` |
| 5 | `5-ascend-mind.dockerfile` | `mindie_sd`, `mindspeed`, `mindspeed_mm` |
| 6 | `6-ascend-agent.dockerfile` | `sii` |
| 7 | `7-ascend-runtime-base.dockerfile` | 无 |
| 8 | `8-ascend-infer.dockerfile` | `triton_ascend`, `sgl_kernel_npu`, `sglang`, `vllm`, `vllm_ascend`, `mindstudio_service_profiler` |
| 9 | `9-ascend-latest.dockerfile` | 无 |

### 2.3 依赖管理

- **config/requirements/4-ascend-torch/npu.txt**：NPU 共享依赖安装入口，仅聚合下面的 NPU 分组文件
- **config/requirements/4-ascend-torch/npu-core.txt**：PyTorch / Python 运行时核心依赖；构建前按包拆成 `torch`、`torchvision`、`torchaudio`、`diffusers` 等显式 wheel artifact，路径为 `tmp/{artifact}/{arch}/`
- **config/requirements/4-ascend-torch/npu-media.txt**：多模态、视频、音频、图片处理依赖
- **config/requirements/4-ascend-torch/npu-modeling.txt**：模型训练、推理基础、分布式运行依赖
- **config/requirements/4-ascend-torch/npu-data-tools.txt**：数据、服务、云客户端和通用运行工具
- **config/requirements/4-ascend-torch/npu-dev-tools.txt**：评估、迁移、性能分析、构建和集成工具
- **config/requirements/9-ascend-infer/ascend-infer.txt**：推理环境依赖
- **config/requirements/10-ascend-latest/latest.txt**：最终发布层的轻量补丁依赖入口
- **/opt/requirements/*.txt**：镜像内从当前 pip 环境导出的依赖快照；第 4 层导出 `ascend-torch.txt`，后续运行时/推理/latest 层继续导出各自环境快照
- **config/requirements/common/exclude.txt**：跨 NPU 层复用的排除依赖

### 2.4 源码 wheel 产物缓存

- **dockerfiles/build-source-artifact.dockerfile**：工程级源码 wheel 构建器，负责在目标基础镜像、目标架构、目标 Python/CANN 环境中编译无法直接从 pip 稳定安装的 wheel。
- **tmp/<artifact>/<version>/<arch>/<wheel>.whl**：源码构建产物的宿主机缓存路径。`arch` 使用 Docker `TARGETARCH` 值 `amd64` / `arm64`。设备专属源码 wheel 使用 `tmp/<artifact>/<version>/<arch>/<device>/<wheel>.whl`。
- **prepare 中的 source artifact 步骤**：由配置层声明需要预构建的源码 wheel，`build_system/artifacts/manager.py` 统一处理缓存命中、版本 wheel 复用和 Docker buildx 导出。新增源码构建产物应扩展通用表，而不是新增专用 Dockerfile。
- **多架构构建约束**：x86/arm 的 wheel 都需要回写到发起构建的宿主机 `tmp` 目录，确保后续 build context 同时包含两个架构的缓存产物。

### 2.5 离线缓存命名规范

离线缓存统一放在仓库根目录 `tmp/`，并以 Dockerfile 实际 `COPY` 路径为稳定契约：

- 普通缓存目录统一为 `tmp/<artifact_name>/<version>/<arch>/`。
- 设备相关缓存目录统一为 `tmp/<artifact_name>/<version>/<arch>/<device>/`。
- 架构目录统一使用 Docker `TARGETARCH`：`amd64`、`arm64`。
- 上游下载 URL 可使用 `x86_64`、`aarch64`、`x64`、Rust target triple 等命名，但准备阶段必须转换成 Dockerfile 消费的规范路径。
- wheel、pip wheel、源码构建 wheel 保留原始 wheel 文件名，放在对应标准目录下。
- CANN toolkit、NNAL 统一放在 `tmp/cann_common/<CANN_VERSION>/<arch>/`。
- 单个二进制也保留标准版本和架构目录，例如 `tmp/sii/latest/amd64/sii`。
- 解压型工具使用标准目录承载 Dockerfile 需要的稳定内容，例如 `tmp/uv/<UV_VERSION>/<arch>/`、`tmp/rustup/stable/<arch>/rust/`、`tmp/nodejs/<NODEJS_VERSION>/<arch>/`。

当前完整缓存路径表见 `docs/ARTIFACT_SCHEMA.md` 的 “Cache Naming Standard”。

### 2.6 测试系统

- **test/test_build_logic.py**：构建逻辑测试
- **test/test_multi_device.py**：多设备测试
- **test/test_log_separation.py**：日志分离测试
- **test/test_refactored_build.py**：重构构建测试

## 3. 构建流程

### 3.1 构建步骤

1. **准备构建环境**：安装Docker和Docker Buildx插件
2. **配置构建参数**：指定架构、设备类型、并行构建等参数
3. **下载依赖**：按 `prepare` 声明准备 CANN、torch_npu 等本地依赖包
4. **构建基础镜像**：构建Ubuntu基础镜像
5. **构建环境镜像**：构建Python环境镜像
6. **构建核心镜像**：构建Ascend Torch环境镜像
7. **构建框架镜像**：构建Ascend Mind和Ascend Infer环境镜像
8. **构建应用镜像**：构建Ascend Agent环境镜像
9. **推送镜像**：推送构建完成的镜像到仓库

### 3.2 构建模式

- **串行构建**：按照依赖顺序依次构建每个镜像
- **并行构建**：同时构建多个不相互依赖的镜像
- **多设备构建**：同时构建不同设备类型的镜像

## 4. 配置管理

### 4.1 配置文件结构

- **config/layers/common.json / gpu.json / npu.json**：按构建场景定义镜像层配置，包括索引、名称、基础镜像和发布属性等
- **config/manifests/architecture.json / devices.json**：定义通用架构映射、设备维度的构建和发布元数据
- **config/artifacts/global-config.json**：定义构建前依赖准备的全局配置；每个 Dockerfile 层按 `download.json` 和 `build.json` 拆分 artifact 元数据并由构建层配置自动加载，具体脚本分别放在 `download/` 和 `build/` 目录，架构映射由 `config/manifests/architecture.json` 单独负责

### 4.2 环境变量

- **CANN_VERSION**：CANN版本
- **MAMBA_ENV**：mamba环境名称
- **DEVICE**：设备类型（a2/a3/a5）
- **TARGETARCH**：目标架构（amd64/arm64）

## 5. 镜像管理

### 5.1 镜像命名规范

- **基础镜像**：`swr.cn-north-4.myhuaweicloud.com/ascend-sact/ubuntu:24.04-base`
- **发布镜像**：`swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-{device}-ubuntu:{tag}`
- **开发镜像**：`swr.cn-north-4.myhuaweicloud.com/ascend-sact/{software}-{version}:{tag}`

### 5.2 镜像版本管理

- **latest**：指向最新版本
- **vX.Y**：语义化版本号
- **{tag}-{arch}**：特定架构的版本

## 6. 扩展性设计

### 6.1 新增软件栈

1. 在 `config/artifacts/<layer>/download.json` 添加直接下载元数据，或在 `config/artifacts/<layer>/build.json` 添加源码构建元数据；全局构建基准镜像等公共配置放在 `global-config.json`
2. 在对应分支的 `config/layers/common.json`、`config/layers/gpu.json` 或 `config/layers/npu.json` 中通过 `prepare` 声明所属构建层
3. 创建或更新对应的 Dockerfile 消费 `tmp/` 中的准备产物
4. 在对应的 `config/requirements/<layer>/` 目录中添加依赖文件

### 6.2 新增设备类型

1. 在 `config/manifests/devices.json` 中添加设备元数据
2. 在 Dockerfile 中添加设备特定的配置
3. 通过配置校验和多设备测试确认设备展开结果

### 6.3 新增架构支持

1. 在构建脚本中添加架构支持
2. 在 Dockerfile 中添加架构特定的配置
3. 确保依赖包支持新架构

## 7. 性能优化

### 7.1 构建性能

- **并行构建**：使用多线程并行构建
- **缓存优化**：使用 Docker Buildx 缓存
- **依赖预下载**：提前下载依赖包

### 7.2 镜像性能

- **多阶段构建**：减小镜像大小
- **层优化**：合理组织 Dockerfile 指令
- **清理临时文件**：减少镜像大小

### 7.3 运行时性能

- **环境变量优化**：合理配置环境变量
- **依赖管理**：减少不必要的依赖
- **资源配置**：合理配置容器资源

## 8. 维护策略

### 8.1 版本管理

- **语义化版本**：使用 vX.Y.Z 版本号
- **分支管理**：main 分支用于稳定版本，dev 分支用于开发
- **标签管理**：使用标签标记重要版本

### 8.2 问题排查

- **日志管理**：详细的构建日志
- **健康检查**：容器健康检查
- **错误处理**：完善的错误处理机制

### 8.3 持续集成

- **CI/CD**：使用 GitHub Actions 或 GitCode CI
- **自动化测试**：自动运行测试用例
- **自动构建**：定期构建最新版本
