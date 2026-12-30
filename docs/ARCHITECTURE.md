# 架构设计文档

ascend-docker 采用"宿主机产物缓存 + Docker 分层构建"的两阶段设计。网络下载、源码 wheel 编译、架构和设备归一化都尽量在构建前完成；Dockerfile 通过 BuildKit bind mount（`stage/${BUILD_VERSION}/...`，由硬链接 staging 零拷贝生成）消费已准备好的本地缓存文件，从而提高 A2/A3/A5 和 amd64/arm64 构建的复用率。

<p align="center">
  <img src="../assets/images/01-layered-architecture.jpg" alt="灵镜分层架构与多设备统一体系" width="95%"/>
</p>

## 1. 镜像层链路

当前层级由 `config/layers/layers-common.json`、`config/layers/layers-gpu.json` 和 `config/layers/layers-npu.json` 定义：

| 层 | 名称 | 主要职责 | Dockerfile |
| --- | --- | --- | --- |
| 1 | `ubuntu` | Ubuntu 24.04、基础 apt 包、uv/uvx、rustup stable、Node.js、入口脚本 | `dockerfiles/1-ubuntu.dockerfile` |
| 2 | `python-runtime` | Miniforge、Python 3.13、mamba/uv/pip 基础配置、NPU CPU PyTorch index | `dockerfiles/2-python-runtime.dockerfile` |
| 3 | `node-toolkit` | Agent 工具链：Codex/OMX、Claude Code、OpenCode、pm2、隧道和代理工具 | `dockerfiles/3-node-toolkit.dockerfile` |
| 4 | `nvidia-cuda-torch` | GPU/CUDA 分支的 PyTorch 环境，不进入 NPU 链路 | `dockerfiles/4-nvidia-cuda-torch.dockerfile` |
| 5 | `ascend-cann-torch` | 共享 CANN toolkit/NNAL、CPU PyTorch、torch_npu、torchvision_npu | `dockerfiles/5-ascend-cann-torch.dockerfile` |
| 6 | `infer-deps` | 通用 Python 依赖基线（all-layer.txt 分组包 + vllm/diffusers/audiotools/yunchang/vllm_omni） | `dockerfiles/6-infer-deps.dockerfile` |
| 7 | `ascend-infer-engines` | NPU 推理引擎：MindSpeed/MindIE + vLLM/SGLang/sgl-kernel-npu/mooncake 等 | `dockerfiles/7-ascend-infer-engines.dockerfile` |
| 8 | `ascend-device` | 设备相关 CANN ops，按 A2/A3/A5 分叉 | `dockerfiles/8-ascend-device.dockerfile` |
| 9 | `ascend-release` | workspace 仓库安装（原层8合入）+ release patch + pip freeze + 最终镜像元数据 + 冒烟验证 + 发布镜像 | `dockerfiles/9-ascend-release.dockerfile` |

NPU 公共目标展开为 `1,2,3,5,6,7,8,9`。其中 `1,2,3,5,6,7` 是 A2/A3/A5 共享层，`8,9` 设置 `device_variant: true` 并按设备生成镜像。最终 release 层是第 9 层，当前配置发布 `ascend-{device}-ubuntu:${GLOBAL_TAG}`，具体版本号由 `config/global-config.json` 的 `${GLOBAL_TAG}` 统一声明（当前发布基线详见 [supported-image.md](../supported-image.md)）。普通构建不默认发布 `latest`；`./build.sh release` 是独立发布动作，用 registry manifest 元数据把 a2/a3/a5 的 `latest` 指向当前版本。

GPU 链路为 `1,2,4`，其中 `4-nvidia-cuda-torch` 是独立的 GPU 分支。

## 2. 多架构与多设备

- 架构维度来自 `config/manifests/architecture.json`。Dockerfile 和缓存路径使用 Docker `TARGETARCH`：`amd64`、`arm64`；下载脚本内部再映射到 `x86_64`、`aarch64`、Node/Rust 专属命名。
- 设备维度来自 `config/manifests/devices.json`。当前支持 `a2`、`a3`、`a5`，分别对应 `Ascend-cann-910b-ops`、`Ascend-cann-A3-ops`、`Ascend-cann-950-ops` 和各自 SOC 版本。
- 默认不指定 `--arch` 时，构建系统生成 `docker buildx build --platform linux/amd64,linux/arm64 --push ...`。指定 `--arch amd64` 或 `--arch arm64` 时生成单平台 `--load` 构建，适合本地验证。
- `device_variant` 只用于真正设备相关的层。当前 CANN toolkit/NNAL、CPU PyTorch、torch_npu、Agent 工具和 runtime 共享内容都在设备分叉之前构建。

## 3. 构建数据流

<p align="center">
  <img src="../assets/images/02-build-engine-internals.jpg" alt="构建引擎内核：SSOT 配置驱动与三阶段零拷贝装配" width="95%"/>
</p>

1. `build_system/cli/build.py` 解析目标、架构、设备和并行参数。
2. `build_system/core/context.py` 读取层级、设备、架构和 artifact 配置。
3. `build_system/artifacts/manager.py` 按 `config/layers/<layer>/download/meta.json` 与 `build/meta.json` 准备本地缓存。直接下载、pip wheel 下载和源码 wheel 构建都会归一化到 `cache/<artifact>/<version>/<arch>/...`。
4. `build_system/planning/image.py` 生成镜像名、base 镜像、build args、registry cache 和 buildx 命令。
5. `build_system/stage/preparer.py` 使用硬链接将本层所需缓存零拷贝装配到 `stage/${BUILD_VERSION}/<layer>/...`，Dockerfile 通过 BuildKit `--mount=type=bind` 消费，避免上下文膨胀。
6. `--push` 多架构构建把各平台镜像层和 manifest list 推送到 SWR；registry cache 通过 `--cache-from/--cache-to` 复用。

远端 ARM builder 本地磁盘上的文件不会自动进入 `COPY` 输入。需要被 Dockerfile 消费的文件必须存在于发起构建机器的 build context 中，或由 BuildKit 缓存/输出机制显式提供。

## 4. Artifact 归属

Artifact 到 Dockerfile 层的归属由 `config/layers/<layer>/download/meta.json` 和 `build/meta.json` 的位置表达：

| 层 | Dockerfile | prepare artifacts |
| --- | --- | --- |
| 1 | `1-ubuntu.dockerfile` | `uv`, `rustup`, `nodejs` |
| 2 | `2-python-runtime.dockerfile` | `miniforge` |
| 3 | `3-node-toolkit.dockerfile` | 无 |
| 4 | `4-nvidia-cuda-torch.dockerfile` | `torch_cuda`, `torchvision_cuda`, `torchaudio_cuda` |
| 5 | `5-ascend-cann-torch.dockerfile` | `cann_common`, `torch_npu`, `torch`, `torchvision`, `torchaudio`, `torchvision_npu` |
| 6 | `6-infer-deps.dockerfile` | `diffusers`, `torchcodec`, `audiotools`, `yunchang`, `vllm`, `vllm_omni` |
| 7 | `7-ascend-infer-engines.dockerfile` | `mindstudio_jupyter`, `triton_ascend`, `mindie_sd`, `mindspeed`, `mindspeed_mm`, `sgl_kernel_npu`, `sglang`, `sglang_omni`, `vllm_ascend`, `memfabric_zbal`, `mindstudio_service_profiler`, `mooncake`, `onnxruntime_cann` |
| 8 | `8-ascend-device.dockerfile` | `cann_device_ops`（A2 另含 `na3d_varlen_npu` 与 `ear_vae_fused_npu` 定制算子） |
| 9 | `9-ascend-release.dockerfile` | 无 |

`cache_reuse` 决定准备粒度：`project_bound` 每版本一份，`arch_bound` 每架构一份，`device_bound` 每架构每设备一份。只有 CANN device ops 和 vLLM Ascend 这类确实随设备变化的产物应使用 `device_bound`。

## 5. 依赖与环境

- `config/layers/6-infer-deps/requirements/all-layer.txt` 是 NPU 共享依赖入口，实际包按 `layer-core.txt`、`layer-media.txt`、`layer-modeling.txt`、`layer-data-tools.txt`、`layer-dev-tools.txt` 分组；`alt-versions.txt` 是并存备选版本。
- NPU 镜像的 `torch`、`torchvision`、`torchaudio` 使用 CPU wheel，`torch_npu` 从本地准备好的 Ascend wheel 单独安装。
- `config/layers/7-ascend-infer-engines/requirements/` 下按推理生态分组（`01-mindspeed-training.txt`、`02-npu-toolkit-base-deps.txt`、`04-memfabric-vllm-ascend.txt` 等）维护推理层依赖。
- `config/layers/common/npu-exclude.txt` 是 NPU 镜像安装时的统一排除清单（排除 NVIDIA CUDA 库）。
- 镜像内 `/opt/requirements/*.txt` 保存主要 conda 环境的 pip freeze 快照；第 9 层集中导出最终状态。

## 6. 关键模块

- `build_system/cli/build.py`：CLI 入口、目标展开、artifact prepare 调度。
- `build_system/core/context.py`：统一构建上下文、配置加载和目标组推导。
- `build_system/artifacts/manager.py`：本地缓存准备、源码 wheel 预构建、架构/设备路径归一化。
- `build_system/planning/dependencies.py`：依赖图和设备特定分类。
- `build_system/planning/image.py`：镜像命名、base 解析、Docker buildx 命令生成。
- `build_system/execution/runner.py`：实际构建执行、跳过已存在镜像、日志和镜像元信息输出。
- `build_system/execution/parallel.py` 与 `multi_device.py`：并行和多设备调度。
- `cache.sh`：只准备或列出构建前软件缓存的操作入口。

## 7. 发布与验证

<p align="center">
  <img src="../assets/images/04-quality-release-lifecycle.jpg" alt="端到端质量门禁、发布自动化与用户交付闭环" width="95%"/>
</p>

- 第 9 层是唯一 `release_image: true` 的 NPU 层。当前 release tags 来自 `config/layers/layers-npu.json` 的 `release.tags`，只包含 `${GLOBAL_TAG}`；显式 `./build.sh release` 才会发布 `latest` 元数据。
- `./build.sh release --dry-run` 会列出 a2/a3/a5 从当前版本 tag 到 `latest` 的 `docker buildx imagetools create` 计划，不执行远端修改。
- 构建完成后可用 `docker buildx imagetools inspect` 检查 release 镜像是否同时包含 `linux/amd64` 和 `linux/arm64`。
- 第 9 层同时内置 `verify-ascend-image --mode runtime-npu`（22 项实机自检）与 `ascend_container_smoke.py`（10 项全栈冒烟），构建前还可运行 `./scripts/agent_check.sh`（5 项本地静态与单测门禁）。

## 8. 多路径构建引擎（华为云 Builder × CNB）

<p align="center">
  <img src="../assets/images/03-multipath-ci-topology.jpg" alt="多路径双架构构建与自动合流（华为云 Builder × CNB）" width="95%"/>
</p>

- **经典双节点模式（`multi-arch-builder`）**：不传 `--arch` 时，由 `ecs-builder`（x86_64）与 `ecs-7db7`（ARM64）一次构建直出双架构统一 manifest。
- **单架构原生旁路（`native-single-arch-builder`）**：传入 `--arch <本机架构>` 或 `NATIVE_SINGLE_ARCH=1` 时，自动跳过 `ARM64_NODE_SSH` 组网检查；配合 `--push --arch-tag-suffix` 将单架构推送为 `:<tag>-amd64` / `:<tag>-arm64`。
- **逐层自动合流（`AUTO_MERGE_MANIFEST=1`）**：`build_system/execution/runner.py` 在每层单架构推送完成后自动检测 SWR 对端架构是否就绪，双端齐全即自动执行 `docker buildx imagetools create` 合成统一双架构 manifest，实现华为云 Builder 与CNB 跨路径无缝衔接（详见 [CNB_CI_GUIDE.md](CNB_CI_GUIDE.md)）。
