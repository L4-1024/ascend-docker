<div align="center">

# 灵镜

**让昇腾没有难跑的模型** — 开箱即用、一站式、可复现的昇腾容器镜像。

[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)
[![Release](https://img.shields.io/badge/Release-v4.9.4-brightgreen.svg)](supported-image.md)
[![Supported Devices](https://img.shields.io/badge/Devices-A2%20%7C%20A3%20%7C%20A5-orange)](https://www.hiascend.com/hardware/ai-server)
[![Architecture](https://img.shields.io/badge/Architecture-amd64%20%7C%20arm64-green)](https://gitcode.com/Ascend-SACT/ascend-docker)
[![Zread](https://img.shields.io/badge/Zread-Ask_AI-_.svg?style=flat&color=0052D9&labelColor=000000&logo=data%3Aimage%2Fsvg%2Bxml%3Bbase64%2CPHN2ZyB3aWR0aD0iMTYiIGhlaWdodD0iMTYiIHZpZXdCb3g9IjAgMCAxNiAxNiIgZmlsbD0ibm9uZSIgeG1sbnM9Imh0dHA6Ly93d3cudzMub3JnLzIwMDAvc3ZnIj4KPHBhdGggZD0iTTQuOTYxNTYgMS42MDAxSDIuMjQxNTZDMS44ODgxIDEuNjAwMSAxLjYwMTU2IDEuODg2NjQgMS42MDE1NiAyLjI0MDFWNC45NjAxQzEuNjAxNTYgNS4zMTM1NiAxLjg4ODEgNS42MDAxIDIuMjQxNTYgNS42MDAxSDQuOTYxNTZDNS4zMTUwMiA1LjYwMDEgNS42MDE1NiA1LjMxMzU2IDUuNjAxNTYgNC45NjAxVjIuMjQwMUM1LjYwMTU2IDEuODg2NjQgNS4zMTUwMiAxLjYwMDEgNC45NjE1NiAxLjYwMDFaIiBmaWxsPSIjZmZmIi8%2BCjxwYXRoIGQ9Ik00Ljk2MTU2IDEwLjM5OTlIMi4yNDE1NkMxLjg4ODEgMTAuMzk5OSAxLjYwMTU2IDEwLjY4NjQgMS42MDE1NiAxMS4wMzk5VjEzLjc1OTlDMS42MDE1NiAxNC4xMTM0IDEuODg4MSAxNC4zOTk5IDIuMjQxNTYgMTQuMzk5OUg0Ljk2MTU2QzUuMzE1MDIgMTQuMzk5OSA1LjYwMTU2IDE0LjExMzQgNS42MDE1NiAxMy43NTk5VjExLjAzOTlDNS42MDE1NiAxMC42ODY0IDUuMzE1MDIgMTAuMzk5OSA0Ljk2MTU2IDEwLjM5OTlaIiBmaWxsPSIjZmZmIi8%2BCjxwYXRoIGQ9Ik0xMy43NTg0IDEuNjAwMUgxMS4wMzg0QzEwLjY4NSAxLjYwMDEgMTAuMzk4NCAxLjg4NjY0IDEwLjM5ODQgMi4yNDAxVjQuOTYwMUMxMC4zOTg0IDUuMzEzNTYgMTAuNjg1IDUuNjAwMSAxMS4wMzg0IDUuNjAwMUgxMy43NTg0QzE0LjExMTkgNS42MDAxIDE0LjM5ODQgNS4zMTM1NiAxNC4zOTg0IDQuOTYwMVYyLjI0MDFDMTQuMzk4NCAxLjg4NjY0IDE0LjExMTkgMS42MDAxIDEzLjc1ODQgMS42MDAxWiIgZmlsbD0iI2ZmZiIvPgo8cGF0aCBkPSJNNCAxMkwxMiA0TDQgMTJaIiBmaWxsPSIjZmZmIi8%2BCjxwYXRoIGQ9Ik00IDEyTDEyIDQiIHN0cm9rZT0iI2ZmZiIgc3Ryb2tlLXdpZHRoPSIxLjUiIHN0cm9rZS1saW5lY2FwPSJyb3VuZCIvPgo8L3N2Zz4K&logoColor=ffffff)](https://zread.ai/L4-1024/ascend-docker)
[![DeepWiki](https://img.shields.io/badge/DeepWiki-Ask_AI-_.svg?style=flat&color=0052D9&labelColor=000000&logo=data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACwAAAAyCAYAAAAnWDnqAAAAAXNSR0IArs4c6QAAA05JREFUaEPtmUtyEzEQhtWTQyQLHNak2AB7ZnyXZMEjXMGeK/AIi+QuHrMnbChYY7MIh8g01fJoopFb0uhhEqqcbWTp06/uv1saEDv4O3n3dV60RfP947Mm9/SQc0ICFQgzfc4CYZoTPAswgSJCCUJUnAAoRHOAUOcATwbmVLWdGoH//PB8mnKqScAhsD0kYP3j/Yt5LPQe2KvcXmGvRHcDnpxfL2zOYJ1mFwrryWTz0advv1Ut4CJgf5uhDuDj5eUcAUoahrdY/56ebRWeraTjMt/00Sh3UDtjgHtQNHwcRGOC98BJEAEymycmYcWwOprTgcB6VZ5JK5TAJ+fXGLBm3FDAmn6oPPjR4rKCAoJCal2eAiQp2x0vxTPB3ALO2CRkwmDy5WohzBDwSEFKRwPbknEggCPB/imwrycgxX2NzoMCHhPkDwqYMr9tRcP5qNrMZHkVnOjRMWwLCcr8ohBVb1OMjxLwGCvjTikrsBOiA6fNyCrm8V1rP93iVPpwaE+gO0SsWmPiXB+jikdf6SizrT5qKasx5j8ABbHpFTx+vFXp9EnYQmLx02h1QTTrl6eDqxLnGjporxl3NL3agEvXdT0WmEost648sQOYAeJS9Q7bfUVoMGnjo4AZdUMQku50McDcMWcBPvr0SzbTAFDfvJqwLzgxwATnCgnp4wDl6Aa+Ax283gghmj+vj7feE2KBBRMW3FzOpLOADl0Isb5587h/U4gGvkt5v60Z1VLG8BhYjbzRwyQZemwAd6cCR5/XFWLYZRIMpX39AR0tjaGGiGzLVyhse5C9RKC6ai42ppWPKiBagOvaYk8lO7DajerabOZP46Lby5wKjw1HCRx7p9sVMOWGzb/vA1hwiWc6jm3MvQDTogQkiqIhJV0nBQBTU+3okKCFDy9WwferkHjtxib7t3xIUQtHxnIwtx4mpg26/HfwVNVDb4oI9RHmx5WGelRVlrtiw43zboCLaxv46AZeB3IlTkwouebTr1y2NjSpHz68WNFjHvupy3q8TFn3Hos2IAk4Ju5dCo8B3wP7VPr/FGaKiG+T+v+TQqIrOqMTL1VdWV1DdmcbO8KXBz6esmYWYKPwDL5b5FA1a0hwapHiom0r/cKaoqr+27/XcrS5UwSMbQAAAABJRU5ErkJggg==)](https://deepwiki.com/L4-1024/ascend-docker)
<br/>

**获取支持的模型列表** → [supported-model](https://gitcode.com/Ascend-SACT/ascend-test/blob/main/reports/total-report.md)  
<br/>

**获取镜像版本** → [supported-image](supported-image.md)
<br/>

<strong>在线交互式 1 分钟镜像选型器</strong>：<a href="https://l4-1024.github.io/ascend-docker/selector/">https://l4-1024.github.io/ascend-docker/selector/</a>

</div>

## 快速开始

### 1 分钟选型与实机自检

| 设备 / 场景 | 架构 | 推荐版本 | 拉取地址 | 核心栈 |
| :--- | :--- | :--- | :--- | :--- |
| **Ascend 910B (A2)** 训推一体 | `amd64` / `arm64` | `v4.9.4`（最新） | `swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.9.4` | CANN 9.2.5 / PyTorch 2.13.0 / vLLM v0.35.0 / SGLang v1.0.1 |
| **Ascend 910C (A3)** 训推一体 | `amd64` / `arm64` | `v4.9.4`（最新） | `swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:v4.9.4` | CANN 9.2.5 / PyTorch 2.13.0 / vLLM v0.35.0 / SGLang v1.0.1 |
| **Ascend 950 (A5)** 训推一体 | `amd64` / `arm64` | `v4.9.4`（最新） | `swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a5-ubuntu:v4.9.4` | CANN 9.2.5 / PyTorch 2.13.0 / vLLM v0.35.0 / SGLang v1.0.1 |

启动容器并运行内置的 **30 秒 NPU 实机自检门禁**（验证 CANN、`torch_npu` 矩阵算力、核心依赖与自定义算子）：

```bash
docker run --rm --net=host --ipc=host \
  --device=/dev/davinci0 --device=/dev/davinci_manager \
  --device=/dev/devmm_svm --device=/dev/hisi_hdc \
  -v /usr/local/Ascend/driver:/usr/local/Ascend/driver:ro \
  swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.9.4 \
  verify-ascend-image --mode runtime-npu
```

> 1 分钟镜像选型器：https://l4-1024.github.io/ascend-docker/selector/｜发版说明见 [v4.9.4 Release Notes](docs/releases/v4.9.4.md)｜实机基准见 [benchmarks](benchmarks/README.md)｜参与贡献与扩展见 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [自定义扩展模板](examples/custom-layer-template/README.md)。


### 拉取当前版本镜像

```bash
tag=v4.9.4

# A2 设备镜像
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:${tag}

# A3 设备镜像
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:${tag}

# A5 设备镜像
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a5-ubuntu:${tag}
```

**预期输出：**
```
v4.9.4: Pulling from ascend-sact/ascend-a2-ubuntu
Status: Image is up to date for swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.9.4
```

### 指定版本

```bash
# 当前版本 v4.9.4 已全量覆盖 A2 / A3 / A5 设备（双架构统一 Index：amd64 + arm64）
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.9.4
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:v4.9.4
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a5-ubuntu:v4.9.4

# 完整版本覆盖情况请查看 supported-image.md
```


> 默认构建只发布版本标签，例如 `v4.9.4`；需要移动 `latest` 时显式执行 `./build.sh release`。完整版本列表请查看 [supported-image](supported-image.md)。

## 项目简介

围绕昇腾已支持的模型，提供开箱即用、一站式、可复现、可持续演进的昇腾容器镜像能力。

### 核心能力

- **开箱即用** — 预装 PyTorch、MindSpeed、vLLM、SGLang 等主流框架
- **多场景覆盖** — 支持模型推理、训练、智能体应用等多种场景
- **多架构支持** — 同时支持 amd64 和 arm64 架构
- **持续演进** — 紧跟开源社区版本，定期更新

### 为什么这样设计

**一套代码同时支持 GPU 和 NPU**

- **性能对标**：GPU 镜像作为性能标尺，NPU 镜像的吞吐、时延、MFU 等指标对标 GPU 基线，量化追赶差距，牵引优化方向
- **环境一致性**：同一套代码、同一版本产出 GPU + NPU 镜像，确保基础运行环境完全一致，消除环境差异带来的对比干扰
- **维护效率**：共享层（1-3、6）代码复用，设备专用层（4-5、7-9）独立演进，避免重复建设和版本漂移

**NPU 同时支持 A2/A3/A5**

- **硬件覆盖**：昇腾 910B（A2）、910C（A3）、950DT 和 950X（A5）等不同代际设备，用户可根据实际硬件选择对应镜像
- **统一构建**：层 1-7 在 A2/A3/A5 间完全共享，仅层 8（设备算子）按设备分别构建，最大化复用、最小化维护成本
- **快速适配**：新增设备型号时，只需添加层 8 的设备算子配置，无需重建整个镜像栈

## 支持的软件栈

镜像提供统一的 Python 环境（mamba base），预装完整的昇腾软件栈，覆盖训练、推理、智能体等多种场景：

| 软件类别 | 关键组件 | 说明 |
|----------|----------|------|
| 基础框架 | PyTorch, CANN, torch_npu | 原生 PyTorch 昇腾适配 |
| 训练加速 | MindSpeed, MindSpeed-MM | 分布式训练、多模态训练 |
| 推理引擎 | vLLM, SGLang, MindIE | 大模型高性能推理 |
| 多模态处理 | diffusers, torchcodec | 图像/视频生成与处理 |
| Agent 工具 | Codex, Claude Code, OpenCode | 智能体开发工具链 |

### 架构层次

<p align="center">
  <img src="assets/images/01-layered-architecture.jpg" alt="灵镜分层架构与多设备统一体系" width="90%"/>
</p>


**镜像链说明**：

| 路径 | 层级链路 | 说明 |
|------|----------|------|
| **NPU 路径** | 1 → 2 → 3 → 5 → 6 → 7 → 8 → 9-ascend-release | 昇腾设备完整链路，支持 A2/A3/A5 |
| **GPU 路径** | 1 → 2 → 3 → 4 → 6 → 9-nvidia-release | CUDA 分支，跳过 NPU 专用层 5/7/8 |

**核心设计原则**：

- **共享层版本对齐**：层 1/2/3/6 在 GPU 和 NPU 路径中完全一致（同工程、同软件版本），确保基础运行环境可对标
- **设备后端分叉**：层 5（CANN）和层 4（CUDA）是分叉点，之后各自进入设备专用层
- **NPU 专用层**：层 7（推理引擎）和层 8（设备算子）仅存在于 NPU 路径
- **设备维度**：层 8 按设备（A2/A3/A5）分别构建，层 9 统一发布

**性能对标**：GPU 镜像作为"标尺"，NPU 镜像的吞吐/时延/MFU 对标 GPU 基线，量化追赶差距、牵引优化方向。

## 安装

### 前置条件

- Docker 29.1.3 及以上版本
- Docker Buildx 插件（用于多架构构建）

```bash
# 验证 Docker 安装
docker --version

# 验证 Docker Buildx
docker buildx version
```

### 配置多架构构建（可选）

```bash
# 注册多架构支持
docker run --rm --privileged tonistiigi/binfmt --install all

# 创建 Buildx 实例
docker buildx create \
  --name multi-arch-builder \
  --driver docker-container \
  --driver-opt "env.BUILDKIT_PROGRESS=plain" \
  --driver-opt "network=host" \
  --platform linux/amd64 \
  --use

# 初始化构建环境
docker buildx inspect multi-arch-builder --bootstrap
```

## 镜像版本

### 版本历史

| 版本 | 日期 | 更新内容 |
|------|------|----------|
| v4.9.4 | 2026.12 | CANN 9.2.5，PyTorch 2.13.0+cpu，torchvision 0.28.0+cpu，vLLM v0.35.0 / vLLM-Omni v0.35.0rc1，vLLM Ascend v0.35.0rc，SGLang v1.0.1，SGLang-Omni 0.3.0，Triton-Ascend 3.6.0.post3，Mooncake v0.3.14，na3d_varlen_npu + ear_vae_fused_npu |
| v4.2 | 2026.07 | CANN 9.0.0，vLLM 0.22.1，vLLM Ascend v0.22.1rc1，SGLang 0.5.14，Mooncake v0.3.8.post1 |
| v4.1 | 2026.06 | vLLM Ascend v0.20.2rc1，Mooncake v0.3.8.post1，vLLM-Omni v0.20.0，SGLang v0.5.13 |
| v4.0 | 2026.05 | A2/A3/A5 分层构建，CANN 9.0.0，Python 3.13，PyTorch 2.11，vLLM 0.19，SGLang 0.5.11 |
| v3.5 | 2026.04.05 | openclaw、vLLM 0.18、CANN 8.5.1 |
| v3.3 | 2026.03.xx | ascend-agent 能力 |
| v3.2 | 2026.03.12 | ascend-agent 能力 |
| v3.1 | 2026.02.26 | A3 镜像支持，transformers:4.57.6，sglang:0.5.9 |
| v3.0 | 2026.02.26 | transformers:5.2.0，sglang:0.5.9，vllm:0.14.1 |
| v2.0 | 2026.01.29 | MOVA 多模态音视频生成模型支持 |
| v1.0 | 2025.12.27 | 首次发布，支持 20+ 大模型 |

### RoadMap

- [ ] CANN/Python/Ubuntu 版本能力协同开源社区
- [ ] 大批量支持昇腾自研 mind 系列训练框架
- [x] CI/CD 流程自动化（华为云双架构 Builder × CNB 16C 多路径构建 + `agent_check` 5 项门禁）
- [ ] 支持 VERL 强化学习组件
- [ ] 扩展更多模型支持

## 开发者构建

<p align="center">
  <img src="assets/images/03-multipath-ci-topology.jpg" alt="多路径双架构构建与自动合流（华为云 Builder × CNB）" width="90%"/>
</p>

### 多路径双架构构建（华为云 Builder × CNB）

仓库原生支持 **三条共存且可自动合流的构建路径**，共享同一套 Dockerfile、配置与 SWR 镜像仓库（详见 [多路径双架构构建指南](docs/CNB_CI_GUIDE.md)）：

| 构建路径 | 命令 / 触发方式 | 适用场景 |
| :--- | :--- | :--- |
| **路径 A · 华为云双架构 Builder（主力）** | `./build.sh --device a2 npu`（`ecs-builder` + `ecs-7db7`） | 正式大版本全量发布（A2/A3/A5）、重编译与全量缓存复用 |
| **路径 B · CNB 16C 并行（云原生并行）** | 手动按钮 / OpenAPI 分别触发 `amd64` + `arm64`（`AUTO_MERGE_MANIFEST=1` 逐层自动合流） | 不开按需 ECS 的日常增量层构建与团队协作验证 |
| **路径 C · 单机单边补齐 / 容灾旁路** | `AUTO_MERGE_MANIFEST=1 ./build.sh --arch amd64 --push --arch-tag-suffix --device a2 npu` | 免 `ARM64_NODE_SSH` 组网，单机调试或跨路径单边补齐自动合流 |

提交或构建前可运行 2 秒本地静态与单测门禁（5 项全绿）：

```bash
./scripts/agent_check.sh
```


### 构建引擎内核（SSOT 配置驱动 + 三阶段零拷贝装配）

<p align="center">
  <img src="assets/images/02-build-engine-internals.jpg" alt="构建引擎内核：SSOT 配置驱动与三阶段零拷贝装配" width="90%"/>
</p>

### 构建命令

```bash
# 克隆项目
git clone https://gitcode.com/Ascend-SACT/ascend-docker.git
cd ascend-docker

# 查看帮助
./build.sh --help

# 构建 npu 镜像 (多架构)
./build.sh npu

# 仅构建 A2 设备镜像
./build.sh --device a2 npu

# 仅构建 A3 设备镜像
./build.sh --device a3 npu

# 构建 a5 设备的 NPU 镜像
./build.sh --device a5 npu

# 构建单个 NPU 层
./build.sh --arch amd64 4
```

### 构建参数

| 参数 | 说明 | 可选值 |
|------|------|--------|
| `-a, --arch` | 目标架构 | amd64, arm64 |
| `-d, --device` | 设备类型 | a2, a3, a5, all |
| `-p, --parallel` | 并行构建 | - |
| `--no-parallel` | 串行构建 | - |
| `-w, --workers` | 并行工作线程数 | 默认 2；`--device all` 发布构建建议 4 |
| `--dry-run` | 仅输出构建计划，不下载依赖、不执行 Docker 构建 | - |
| `--force` | 目标镜像已存在时仍强制重新构建 | - |

默认构建前会通过 `docker buildx imagetools inspect` 检查目标镜像是否已包含期望架构。已完整发布的镜像会跳过，便于 release 全量构建从缺失层恢复；需要重建时使用 `--force`。

### 构建目标

| 目标 | 说明 |
|------|------|
| `1` | Ubuntu 基础镜像 |
| `2` | Python 环境 |
| `3` | CUDA PyTorch 环境 |
| `4` | CANN 环境 + ascend-torch |
| `5` | ascend-mind 环境 |
| `6` | ascend-agent 基础工具层 |
| `7` | ascend runtime 基础层 |
| `8` | ascend-device 设备算子层 |
| `9` | ascend-infer 推理基线层 |
| `10` | 轻量 release patch 和最终发布层 |
| `npu` | 全部 npu 镜像 (1,2,4,5,6,7,8,9,10) |
| `release` | 基于当前版本镜像显式发布 a2/a3/a5 的 `latest` 元数据 |

构建图按场景从 `config/layers/layers-common.json`、`layers-gpu.json`、`layers-npu.json` 组合生成，`gpu` / `npu` 公共目标最终层由对应场景的发布层或最高层推导；完整依赖链由各层的 `base.index` 推导。设备和架构元数据集中在 `config/manifests/`。NPU 链路中第 5-7 层保持设备无关，第 8 层开始按设备分叉安装 CANN ops，第 9 层继续按设备构建最终发布层。下载元数据和源码产物缓存元数据按 Dockerfile 层拆分在 `config/layers/<layer>/download/meta.json` 与 `build/meta.json`，每层需要提前缓存的软件列表也从这两份元数据自动推导；全局配置在 `config/global-config.json`。架构映射由 `config/manifests/architecture.json` 提供。第 9 层是发布层，做 release patch + workspace 仓库安装 + pip freeze，并按 `config/layers/layers-npu.json` 发布 `ascend-{device}-ubuntu:${GLOBAL_TAG}`。

`release` 是独立发布动作，不会构建镜像层。执行 `./build.sh release --dry-run` 可查看将要移动的 a2/a3/a5 源镜像和 `latest` 目标；确认当前版本镜像完整后执行 `./build.sh release`，通过 `docker buildx imagetools create` 将 `latest` 指向当前 `GLOBAL_TAG`。

当前 artifact 到 1-9 层的映射如下，来源是 `config/layers/<layer>/download/meta.json` 和 `build/meta.json`：

| 层 | Dockerfile | prepare artifacts |
| --- | --- | --- |
| 1 | `1-ubuntu.dockerfile` | `uv`, `rustup`, `nodejs` |
| 2 | `2-python-runtime.dockerfile` | `miniforge` |
| 3 | `3-node-toolkit.dockerfile` | 无 |
| 4 | `4-nvidia-cuda-torch.dockerfile` | `torch_cuda`, `torchvision_cuda`, `torchaudio_cuda` |
| 5 | `5-ascend-cann-torch.dockerfile` | `cann_common`, `torch_npu`, `torch`, `torchvision`, `torchaudio`, `torchvision_npu` |
| 6 | `6-infer-deps.dockerfile` | `diffusers`, `torchcodec`, `audiotools`, `yunchang`, `vllm`, `vllm_omni` |
| 7 | `7-ascend-infer-engines.dockerfile` | `mindstudio_jupyter`, `triton_ascend`, `mindie_sd`, `mindspeed`, `mindspeed_mm`, `sgl_kernel_npu`, `sglang`, `vllm_ascend`, `memfabric_zbal`, `mindstudio_service_profiler`, `mooncake`, `onnxruntime_cann` |
| 8 | `8-ascend-device.dockerfile` | `cann_device_ops` |
| 9 | `9-ascend-release.dockerfile` / `9-nvidia-release.dockerfile` | 无 |

## 目录结构

```
ascend-docker/
├── build.sh                       # 构建入口脚本
├── cache.sh                       # 缓存管理入口
├── stage.sh                       # 阶段化装配入口
├── config/                        # 配置文件
│   ├── global-config.json         # 全局版本配置
│   ├── layers/                    # 镜像层定义
│   │   ├── layers-common.json     # 共享层（1-3）
│   │   ├── layers-gpu.json        # GPU/CUDA 分支层（4）
│   │   ├── layers-npu.json        # NPU/Ascend 分支层（5-9）
│   │   ├── 1-ubuntu/              # 各层软件清单和元数据
│   │   ├── 2-python-runtime/
│   │   ├── 3-node-toolkit/
│   │   ├── 4-nvidia-cuda-torch/
│   │   ├── 5-ascend-cann-torch/
│   │   ├── 6-infer-deps/
│   │   ├── 7-ascend-infer-engines/
│   │   ├── 8-ascend-device/
│   │   └── 9-ascend-release/
│   ├── manifests/                 # 构建清单
│   │   ├── architecture.json      # 通用架构映射
│   │   └── devices.json           # NPU 设备元数据
│   └── secrets/                   # 密钥配置
├── dockerfiles/                   # Dockerfile（9 层）
│   ├── 1-ubuntu.dockerfile
│   ├── 2-python-runtime.dockerfile
│   ├── 3-node-toolkit.dockerfile
│   ├── 4-nvidia-cuda-torch.dockerfile
│   ├── 5-ascend-cann-torch.dockerfile
│   ├── 6-infer-deps.dockerfile
│   ├── 7-ascend-infer-engines.dockerfile
│   ├── 8-ascend-device.dockerfile
│   └── 9-ascend-release.dockerfile
├── build_system/                  # 镜像构建与软件缓存业务代码
│   ├── cli/                       # CLI 入口和目标调度
│   ├── core/                      # BuildContext 等核心上下文
│   ├── config/                    # 配置加载、校验和管理
│   ├── artifacts/                 # 软件缓存、下载和源码 wheel 预构建
│   ├── planning/                  # 依赖图、镜像命名和 buildx 命令规划
│   ├── execution/                 # Docker 构建执行、多设备和并行调度
│   └── stage/                     # 阶段化装配逻辑
├── test/                          # 测试用例
└── assets/                        # 资源文件
```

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

### 容器冒烟验证

第 10 层发布镜像内置轻量验证入口：

```bash
# 运行所有已发现的分层测试脚本
smoke

# 仅运行指定层的测试
smoke --layers 5 7 8

# 输出 JSON，便于 CI/巡检系统采集
smoke --json
```

## 相关项目

| 项目 | 说明 |
|------|------|
| [ascend-docker](https://gitcode.com/Ascend-SACT/ascend-docker) | 容器镜像构建工具 |
| [ascend-test](https://gitcode.com/Ascend-SACT/ascend-test) | 镜像配套模型测试验证工具 |
| [ascend-inference](https://gitcode.com/Ascend-SACT/ascend-inference) | 昇腾推理框架适配 |

## 免责说明

本代码仓提供示例镜像构建脚本和 Dockerfile，仅供开发者参考学习。当前内容不建议直接用于生产环境，使用者需结合各自场景识别潜在风险。

联系我们：lileliao@foxmail.com

### 端到端质量门禁、发布自动化与交付闭环

<p align="center">
  <img src="assets/images/04-quality-release-lifecycle.jpg" alt="端到端质量门禁、发布自动化与用户交付闭环" width="90%"/>
</p>

## 文档导航

| 文档 | 内容说明 |
| :--- | :--- |
| [supported-image.md](supported-image.md) | 全量已发布镜像版本、设备覆盖与拉取地址（SSOT） |
| [docs/USAGE_GUIDE.md](docs/USAGE_GUIDE.md) | 镜像拉取、容器启动、NPU 设备挂载与 30s 自检门禁指南 |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 8 层镜像架构、BuildKit Staging、Artifact 归属与多路径构建引擎 |
| [docs/CNB_CI_GUIDE.md](docs/CNB_CI_GUIDE.md) | 华为云 Builder × CNB多路径构建与自动合流手册 |
| [docs/BUILD_GUIDE.md](docs/BUILD_GUIDE.md) | 本地与多机环境准备、缓存预热、分步构建与版本发布操作手册 |
| [docs/FAQ.md](docs/FAQ.md) | 常见安装、驱动挂载、网络源与多架构构建问题排查 |
