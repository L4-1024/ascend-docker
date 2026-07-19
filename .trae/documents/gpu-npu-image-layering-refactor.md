# GPU/NPU 镜像分层重构与依赖重组方案

## 概述

基于当前 ascend-docker 仓库的 10 层 NPU 镜像链，重构为同时支撑 GPU 和 NPU 两大硬件场景、覆盖「数据/训练/推理」三大业务阶段的镜像体系。核心改动点：

1. **GPU/NPU 均拆分为"硬件基础层 + Python 依赖层"两层**：GPU 拆为 `cuda`（CUDA toolkit）+ `python-deps`（Python 场景依赖）；NPU 对应拆分现有 layer 4，将 CANN 安装与 Python 依赖安装分离
2. **重构构建系统支持跨 type index 复用**：将层标识从"裸 index"升级为 `(layer_type, index)` 复合标识，使 GPU 和 NPU 各自维护独立的 index 序列（都有 3=硬件层, 4=Python层），NPU 现有 index 5-10 无需平移
3. **NPU 三环境合并**：取消 ascend-mind/ascend-infer symlink，所有 NPU 层的 Python 包安装到同一个 conda env
4. **依赖按「场景+设备类型」重新划分**：requirements 文件按 数据/训练/推理 三场景组织，通过文件名标签区分 gpu/npu/npu-a2/npu-a3/npu-a5
5. **统一安装脚本封装**：创建 `scripts/install_wheels.sh`，Dockerfile 中只需 COPY whl + 调用脚本

---

## 当前状态分析

### 现有镜像链

```
common:  1-ubuntu → 2-python
gpu:                      → 3-cuda-torch (单层, CUDA toolkit + Python 依赖混在一起)
npu:                      → 4-ascend-torch (CANN + Python 依赖混在一起) → 5-ascend-mind → 6-ascend-agent → 7-ascend-runtime-base → 8-ascend-device(a2/a3/a5) → 9-ascend-infer(a2/a3/a5) → 10-ascend-latest(a2/a3/a5)
```

### 当前问题

1. **GPU 覆盖不足**：layer 3 把 CUDA toolkit 安装和 Python 依赖安装混在一层，只有 `cuda.txt`(7个包)，没有训练/推理场景支持
2. **NPU layer 4 职责过重**：CANN 安装（toolkit/nnal/ops拆分）和 Python 依赖安装（5个requirements文件 + 8个源码whl）全部在一层，重建成本高
3. **三环境 symlink 冗余**：layer 5/9 通过 `ln -sf ascend-torch ascend-mind/ascend-infer` 做假环境隔离，实际是同一个 conda env
4. **依赖划分不合理**：`config/requirements/4-ascend-torch/` 下的 `npu-core/media/modeling/data-tools/dev-tools` 划分维度混乱——既有按功能(media)划分，也有按用途(dev-tools)划分，没有按业务场景(数据/训练/推理)划分
5. **GPU/NPU 依赖无对等关系**：GPU 的 `cuda.txt` 和 NPU 的 `npu.txt` 完全独立，大量共享包重复定义且版本可能不一致
6. **设备差异未在依赖层体现**：A2/A3/A5 的 Python 依赖差异完全靠 Dockerfile 内联条件判断，没有在 requirements 文件层面区分

### 缓存机制现状（保持不变）

- `cache_reuse` 三级模式：`project_bound`(纯Python包跨架构复用) / `arch_bound`(按CPU架构区分) / `device_bound`(按架构+设备区分)
- 缓存路径：`tmp/<artifact>/<version>/[<arch>]/[<device>]/`
- 源码构建通过 `build-source-artifact.dockerfile` 隔离执行，输出到本地缓存
- Dockerfile 只从 `tmp/` COPY 产物，不做网络下载

---

## 提议变更

### 变更 1: GPU/NPU 镜像链拆分为"硬件基础层 + Python 依赖层"

**目标**：将 CUDA toolkit 和 CANN 的安装与 Python 依赖安装分离，硬件基础层稳定少变，Python 依赖层可独立重建。

#### 新镜像链结构

```
common:  1-ubuntu → 2-python
gpu:                      → 3-cuda          → 4-gpu-python-deps  (GPU 链, 2层)
npu:                      → 3-cann          → 4-ascend-torch     → 5-ascend-mind → 6-ascend-agent → 7-ascend-runtime-base → 8-ascend-device(a2/a3/a5) → 9-ascend-infer(a2/a3/a5) → 10-ascend-latest(a2/a3/a5)
                              (新增)           (拆分后仅Python       (不变)           (不变)            (不变)                    (不变)                       (不变)                       (不变)
                                                依赖, base改为3)
```

**详细说明**：

**GPU 侧拆分（2层）**：
- **`3-cuda`**（新）：仅安装 CUDA toolkit（apt + CUDA keyring），创建 conda env `python-deps`，不安装任何 Python 包
  - base: `2-python`
  - Dockerfile: 从现有 `3-cuda-torch.dockerfile` 拆出 CUDA toolkit 安装部分
  - artifact: 无新增（CUDA 从 apt 安装）
  
- **`4-gpu-python-deps`**（新）：安装 GPU 侧 Python 依赖，按数据/训练/推理场景组织
  - base: `3-cuda`
  - Dockerfile: 新建 `4-gpu-python-deps.dockerfile`
  - 安装 CUDA PyTorch（`--index-url cu130`）+ 场景 requirements 文件
  - artifact: `audiotools`（从 layer 3 迁移）

**NPU 侧拆分（2层，拆自原 layer 4）**：
- **`3-cann`**（新）：仅安装 CANN toolkit + NNAL，创建 conda env `ascend-torch`，不安装任何 Python 包
  - base: `2-python`
  - Dockerfile: 从现有 `4-ascend-torch.dockerfile` 拆出 CANN 安装部分（builder stage 的 CANN 部分 + runtime stage 的 CANN COPY + 环境变量设置）
  - artifact: `cann_common`（从原 layer 4 迁移）
  - `device_variant: false`（CANN toolkit/nnal 跨设备共享）

- **`4-ascend-torch`**（原 layer 4，拆分后仅 Python 依赖）：安装 NPU 侧 Python 依赖，按数据/训练/推理场景组织
  - base: `3-cann`
  - Dockerfile: 从现有 `4-ascend-torch.dockerfile` 拆出 Python 依赖安装部分
  - 安装 CPU PyTorch + 场景 requirements 文件 + 源码 whl（torch_npu/onnxruntime_cann/torchvision_npu 等）
  - artifact: `torch`, `torchvision`, `torchaudio`, `diffusers`, `torch_npu`, `mindstudio_jupyter`, `torchcodec`, `triton_ascend`, `onnxruntime_cann`, `torchvision_npu`, `yunchang`, `audiotools`（从原 layer 4 迁移）
  - `device_variant: false`

#### index 编号方案

由于现有 NPU 链使用 index 4-10，GPU 链使用 index 3，拆分后需要避免 index 冲突。

**方案选择：重构构建系统支持跨 type index 复用（方案 A）**

当前构建系统以 index 为全局唯一标识，不支持跨 type 复用。**选择重构构建系统**，使层标识从"裸 index"升级为 `(layer_type, index)` 复合标识，这样 GPU 和 NPU 各自维护独立的 index 序列，无需 NPU 全链 index 平移。

**重构后的镜像链**：

- **GPU 链**：`3-cuda`(type=gpu), `4-gpu-python-deps`(type=gpu)
- **NPU 链**：`3-cann`(type=npu, 新增), `4-ascend-torch`(type=npu, 拆分后仅 Python 依赖), `5-ascend-mind`(原5不变), `6-ascend-agent`(原6不变), `7-ascend-runtime-base`(原7不变), `8-ascend-device`(原8不变), `9-ascend-infer`(原9不变), `10-ascend-latest`(原10不变)

**优势**：
- NPU 链 index 5-10 完全不变，无需平移，减少大量重命名工作
- GPU 和 NPU 的 index 语义对等（都有 3=硬件基础层, 4=Python 依赖层）
- 构建系统升级后更健壮，支持未来更多 type 场景

**构建系统重构核心**：将所有以裸 index 为标识的方法升级为 `(layer_type, index)` 复合标识，详见变更 8。

#### 涉及文件

**配置与 Dockerfile 变更**（NPU index 5-10 不变，无需重命名）：
- 修改：`config/layers/gpu.json` — 新增 index 4 `gpu-python-deps`
- 修改：`config/layers/npu.json` — 新增 index 3 `cann`，修改 index 4 `ascend-torch` 的 base 从 2 改为 3
- 新建：`dockerfiles/3-cuda.dockerfile` — CUDA toolkit only
- 新建：`dockerfiles/4-gpu-python-deps.dockerfile` — GPU Python 依赖
- 新建：`dockerfiles/3-cann.dockerfile` — CANN toolkit only（从原 4-ascend-torch 拆出）
- 修改：`dockerfiles/4-ascend-torch.dockerfile` — 移除 CANN 安装部分，仅保留 Python 依赖安装
- 新建：`config/artifacts/3-cann/download.json` — 迁移 `cann_common` 从 `4-ascend-torch/download.json`
- 修改：`config/artifacts/4-ascend-torch/download.json` — 移除 `cann_common`，保留 Python 相关 artifact
- 重命名/拆分：`config/artifacts/3-cuda-torch/` → `config/artifacts/3-cuda/`（空）和 `config/artifacts/4-gpu-python-deps/build.json`（audiotools）
- 新建：`config/requirements/4-gpu-python-deps/` — GPU 数据场景依赖

**构建系统重构**（支持跨 type index 复用，详见变更 8）：
- `build_system/core/context.py` — `get_config`, `build_dependencies`, `all_indices` 等核心方法
- `build_system/config/validator.py` — index 唯一性校验改为按 type 分组
- `build_system/config/loader.py` — `_final_layer_for_type` 返回值携带 type
- `build_system/planning/image.py` — `get_base_image`, `get_dest_image`, `create_image_build_plan` 等
- `build_system/planning/dependencies.py` — `topological_sort_with_levels`, `classify_images_by_device`
- `build_system/execution/runner.py` — `prepare_environment`, `build_single_image`, `write_ascend_install_md`
- `build_system/execution/release.py` — `release_image_name`
- `build_system/cli/build.py` — `prepare_build_targets`, `artifact_prepare_tasks`, `dry_run_plan` 等
- `build_system/cli/cache.py` — `list_prepare_artifacts` 调用路径
- `build_system/artifacts/metadata.py` — `list_prepare_artifacts`
- `build_system/artifacts/prepare.py` — `_layer_config_for_index`, `prepare_build_dependencies`
- `test/*.py` — 更新硬编码 index 断言为复合标识

---

### 变更 2: 依赖文件按「场景+设备类型」重组

**目标**：将 `config/requirements/` 下的文件从「按功能模块划分」改为「按业务场景(数据/训练/推理) × 硬件类型(gpu/npu/npu-a2/npu-a3/npu-a5)划分」。

#### 新目录结构

```
config/requirements/
├── common/                          # GPU/NPU 全局共享
│   └── exclude.txt                  # 排除清单(现有, 保持)
│
├── 4-ascend-torch/                  # NPU 数据场景层 (Python 依赖层)
├── 4-gpu-python-deps/               # GPU 数据场景层 (Python 依赖层)
│   (两层共享 data-common.txt, 通过 -r 引用)
│
├── 5-ascend-mind/                   # 训练场景层 (NPU, 不变)
│   ├── train-common.txt             # GPU+NPU 共享训练依赖
│   ├── train-gpu.txt                # GPU 独有训练依赖
│   ├── train-npu.txt                # NPU 共享训练依赖(mindspeed等)
│   ├── train-npu-a2.txt
│   ├── train-npu-a3.txt
│   ├── train-npu-a5.txt
│
├── 9-ascend-infer/                  # 推理场景层 (不变)
│   ├── infer-common.txt             # GPU+NPU 共享推理依赖
│   ├── infer-gpu.txt                # GPU 独有推理依赖(vllm/sglang CUDA版)
│   ├── infer-npu.txt                # NPU 共享推理依赖
│   ├── infer-npu-a2.txt
│   ├── infer-npu-a3.txt
│   ├── infer-npu-a5.txt
│
├── 7-ascend-runtime-base/           # 保持, 多版本导出 (不变)
│   └── multi-version.txt
│
├── 10-ascend-latest/                # 保持, 轻量补丁 (不变)
│   └── latest.txt
│
└── 6-ascend-agent/                  # 保持, agent工具层 (不变, 无Python依赖重组)
```

**数据场景文件**（在 `4-ascend-torch/` 和 `4-gpu-python-deps/` 下）：

```
4-ascend-torch/                      4-gpu-python-deps/
├── data-common.txt  ←─共享─→       ├── data-common.txt  (-r ../4-ascend-torch/data-common.txt)
├── data-npu.txt                     ├── data-gpu.txt
├── data-npu-a2.txt                  └── (无设备变体)
├── data-npu-a3.txt
└── data-npu-a5.txt
```

#### 具体包归属重组

**从现有 npu-core.txt / npu-media.txt / npu-modeling.txt / npu-data-tools.txt / npu-dev-tools.txt → 重新分配到 data/train/infer 三场景**：

| 场景 | 文件 | 关键包 | 来源 |
|------|------|--------|------|
| 数据-共享 | `data-common.txt` | pandas, numpy, pyarrow, openai, streamlit, tqdm, pyyaml, boto3, modelscope, pytest, setuptools, jinja2, tensorboard | npu-data-tools.txt + npu-dev-tools.txt 中的通用工具 |
| 数据-GPU | `data-gpu.txt` | (CUDA PyTorch 安装在 Dockerfile 中单独处理, 此处放 GPU 独有数据工具) | cuda.txt 中的 accelerate/torchcodec |
| 数据-NPU | `data-npu.txt` | torch(CPU), torchvision, torchaudio, diffusers, torch_npu, onnxruntime_cann, torchvision_npu, torchcodec, triton_ascend, decord2, opencv, av, librosa, open_clip_torch, ultralytics, pyiqa | npu-core.txt + npu-media.txt + 源码whl |
| 数据-NPU-A2 | `data-npu-a2.txt` | (A2 独有数据依赖, 如有) | — |
| 数据-NPU-A3 | `data-npu-a3.txt` | (A3 独有数据依赖) | — |
| 数据-NPU-A5 | `data-npu-a5.txt` | (A5 独有数据依赖) | — |
| 训练-共享 | `train-common.txt` | transformers, tokenizers, accelerate, peft, einops, omegaconf, trl, mmengine, ray, h5py, sentencepiece, torchinfo, rotary-embedding-torch | npu-modeling.txt 中的训练框架包 |
| 训练-GPU | `train-gpu.txt` | (GPU 训练独有, 如 DeepSpeed CUDA版) | — |
| 训练-NPU | `train-npu.txt` | mindspeed, mindspeed_mm, mindie_sd, yunchang, audiotools, portalocker, rich, xlsxwriter, openpyxl | 5-ascend-mind build.json + npu-modeling.txt 中的 NPU 独有 |
| 训练-NPU-A2/A3/A5 | `train-npu-{device}.txt` | (设备独有训练依赖) | — |
| 推理-共享 | `infer-common.txt` | sglang-router, outlines-core, ml-dtypes | 9-ascend-infer/ascend-infer.txt |
| 推理-GPU | `infer-gpu.txt` | vllm(CUDA), sglang(CUDA) | 新增 |
| 推理-NPU | `infer-npu.txt` | vllm, vllm_ascend, sglang, sgl_kernel_npu, memfabric_zbal, mooncake, vllm_omni, mindstudio_service_profiler | 9-ascend-infer build.json 中的源码whl |
| 推理-NPU-A2/A3/A5 | `infer-npu-{device}.txt` | (设备独有推理依赖, 如 device_bound 的 vllm_ascend) | — |

**注意**：`data-npu-a2.txt` 等设备独有文件如果当前为空，创建占位文件(带注释说明)保持结构一致性。

**涉及文件**：
- 删除：`config/requirements/4-ascend-torch/npu.txt`, `npu-core.txt`, `npu-media.txt`, `npu-modeling.txt`, `npu-data-tools.txt`, `npu-dev-tools.txt`（重命名目录为 `6-ascend-torch/` 后删除旧文件）
- 删除：`config/requirements/3-cuda-torch/cuda.txt`
- 删除：`config/requirements/9-ascend-infer/ascend-infer.txt`（重命名目录为 `11-ascend-infer/` 后删除旧文件）
- 新建：上述新目录结构中的所有 `.txt` 文件
- 修改：`config/requirements/common/exclude.txt` — 检查是否需要增加 NPU 推理场景相关的排除项

---

### 变更 3: 创建统一安装脚本

**目标**：封装 "COPY whl + uv pip install" 的重复模式，Dockerfile 中一行调用完成安装。

**新建文件**：`scripts/install_wheels.sh`

```bash
#!/bin/bash
# 统一 Python 包安装脚本
# 用法: install_wheels.sh <requirements_dir> <scenario> <hardware> [device]
#   scenario: data | train | infer
#   hardware: gpu | npu
#   device:   a2 | a3 | a5 (仅 npu 时有效)
# 示例: install_wheels.sh /tmp/requirements data npu a2

set -euo pipefail

REQ_DIR="${1:?missing requirements_dir}"
SCENARIO="${2:?missing scenario}"
HARDWARE="${3:?missing hardware}"
DEVICE="${4:-}"

EXCLUDE_FILE="${REQ_DIR}/exclude.txt"
EXCLUDE_ARG=""
[ -f "${EXCLUDE_FILE}" ] && EXCLUDE_ARG="--exclude ${EXCLUDE_FILE}"

# 安装顺序：common → hardware → device-specific
FILES=()
# 1. 场景+硬件共享 (data-common.txt / train-common.txt / infer-common.txt)
COMMON_FILE="${REQ_DIR}/${SCENARIO}-common.txt"
[ -f "${COMMON_FILE}" ] && FILES+=("${COMMON_FILE}")
# 2. 场景+硬件特定 (data-gpu.txt / data-npu.txt / ...)
HW_FILE="${REQ_DIR}/${SCENARIO}-${HARDWARE}.txt"
[ -f "${HW_FILE}" ] && FILES+=("${HW_FILE}")
# 3. NPU 设备特定 (data-npu-a2.txt / ...)
if [ "${HARDWARE}" = "npu" ] && [ -n "${DEVICE}" ]; then
    DEVICE_FILE="${REQ_DIR}/${SCENARIO}-${HARDWARE}-${DEVICE}.txt"
    [ -f "${DEVICE_FILE}" ] && FILES+=("${DEVICE_FILE}")
fi

for f in "${FILES[@]}"; do
    echo "[install_wheels] installing $(basename ${f})"
    uv pip install -r "${f}" ${EXCLUDE_ARG} --prerelease=allow --no-cache-dir
    uv cache clean
done

# 安装本地预构建 whl 包 (从 /tmp/ 目录)
shopt -s nullglob
WHEELS=(/tmp/*.whl)
if [ ${#WHEELS[@]} -gt 0 ]; then
    echo "[install_wheels] installing ${#WHEELS[@]} local wheel(s)"
    for wheel in "${WHEELS[@]}"; do
        # torch_npu 需要 --no-deps (由本地 wheel 提供, 避免 uv 拒绝 excluded 依赖)
        if [[ "$(basename ${wheel})" == torch_npu-* ]]; then
            uv pip install "${wheel}" --no-deps --no-cache-dir
        else
            uv pip install "${wheel}" ${EXCLUDE_ARG} --no-cache-dir
        fi
    done
    uv cache clean
    rm -f /tmp/*.whl
fi
```

**涉及文件**：
- 新建：`scripts/install_wheels.sh`

---

### 变更 4: NPU 三环境合并为单一 conda env

**目标**：取消 layer 5/9 的 symlink 机制，所有 NPU 层直接在 `ascend-torch` 这个单一 conda env 中追加安装。

**conda env 说明**：当前使用的是 `mamba create -n ascend-torch`（在 `3-cann` 层创建），**不是 base 环境**。base 环境是 `/opt/mamba` 自身的 root env，只用于运行 mamba/conda 命令本身。`ascend-torch` 是一个独立的 Python 3.13 conda env，所有 NPU 层的 Python 包都安装到 `/opt/mamba/envs/ascend-torch/lib/python3.13/site-packages/` 中。合并后不再创建 `ascend-mind`/`ascend-infer` symlink，用户通过 `conda activate ascend-torch` 即可使用全部包。

**builder/runtime 两阶段模式**：所有 Python 依赖安装层（`4-ascend-torch`, `5-ascend-mind`, `9-ascend-infer`）保持 builder+runtime 两阶段构建：
- **builder 阶段**：COPY whl/requirements 文件 + 执行 `install_wheels.sh` 安装，安装产物落到 `/opt/mamba/envs/ascend-torch/`
- **runtime 阶段**：`FROM ${BASE_IMAGE}`（继承父镜像），仅 `COPY --from=builder /opt/mamba/envs/ascend-torch /opt/mamba/envs/ascend-torch`，不携带 COPY 的 whl 源文件和 uv cache

这样每层的最终镜像只包含安装结果，不含临时下载的 whl 包和 pip cache，控制镜像体积。

#### 4a. `dockerfiles/5-ascend-mind.dockerfile`（不变）
- 删除：`RUN ln -sf /opt/mamba/envs/ascend-torch /opt/mamba/envs/ascend-mind`
- 修改：注释更新为 "直接在 ascend-torch 环境中追加安装训练框架包"
- SHELL 已经是 `mamba run -n ascend-torch`，无需改动

#### 4b. `dockerfiles/9-ascend-infer.dockerfile`（不变）
- 删除：symlink 创建行 (`ln -sf.*ascend-infer`)
- 修改：注释更新为 "直接在 ascend-torch 环境中追加安装推理引擎包"
- SHELL 已经是 `mamba run -n ascend-torch`，无需改动

#### 4c. `dockerfiles/10-ascend-latest.dockerfile`（不变）
- 修改：`pip freeze` 生成的快照文件从三个(`ascend-torch.txt`/`ascend-mind.txt`/`ascend-infer.txt`)改为只生成一个 `ascend-torch.txt`

#### 4d. `config/layers/npu.json`
- 无需改动 layer 配置，symlink 是 Dockerfile 内行为

---

### 变更 5: Dockerfile 拆分与安装模式统一化

#### 5a. 新建 `dockerfiles/3-cuda.dockerfile`（GPU 硬件基础层）

从现有 `3-cuda-torch.dockerfile` 拆出 CUDA toolkit 安装部分：

```dockerfile
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder
ARG AUTHOR=place_holder
ARG PYTHON_VERSION=place_holder

# 创建 conda env
RUN mamba create -n python-deps python=${PYTHON_VERSION} -y && \
    mamba clean -a -y

SHELL ["mamba","run","-n","python-deps","/bin/bash", "-o", "pipefail", "-c"]

# 安装 CUDA toolkit
RUN wget https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2404/x86_64/cuda-keyring_1.1-1_all.deb && \
    dpkg -i cuda-keyring_1.1-1_all.deb && \
    apt-get update && \
    apt-get -y install cuda-toolkit-13-0 && \
    rm -f cuda-keyring_1.1-1_all.deb

ENV PATH=/usr/local/cuda-13.0/bin:$PATH
ENV LD_LIBRARY_PATH=/usr/local/cuda-13.0/lib64:$LD_LIBRARY_PATH

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
```

#### 5b. 新建 `dockerfiles/4-gpu-python-deps.dockerfile`（GPU Python 依赖层）

```dockerfile
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG DEST_IMAGE=place_holder
ARG AUTHOR=place_holder
ARG AUDIOTOOLS_VERSION=place_holder
ARG SCENARIO=data

ENV REQUIREMENTS_DIR=/tmp/requirements
RUN mkdir -p ${REQUIREMENTS_DIR}

SHELL ["mamba","run","-n","python-deps","/bin/bash", "-o", "pipefail", "-c"]

COPY config/requirements/common/* ${REQUIREMENTS_DIR}/
COPY config/requirements/4-gpu-python-deps/* ${REQUIREMENTS_DIR}/
COPY config/requirements/4-ascend-torch/data-common.txt ${REQUIREMENTS_DIR}/
COPY tmp/audiotools/${AUDIOTOOLS_VERSION}/descript_audiotools-*.whl /tmp/
COPY scripts/install_wheels.sh /usr/local/bin/install_wheels.sh

RUN chmod +x /usr/local/bin/install_wheels.sh && \
    # CUDA PyTorch 单独安装(需要 cu130 索引)
    uv pip install torch==2.10.0 torchvision==0.25.0 torchaudio==2.10.0 \
        --index-url https://download.pytorch.org/whl/cu130 \
        --extra-index-url https://pypi.tuna.tsinghua.edu.cn/simple && \
    # 按场景安装 Python 依赖
    install_wheels.sh ${REQUIREMENTS_DIR} ${SCENARIO} gpu

### runtime stage — 仅拷贝安装结果
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder

COPY --from=builder /opt/mamba/envs/python-deps /opt/mamba/envs/python-deps

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
```

#### 5c. 新建 `dockerfiles/3-cann.dockerfile`（NPU 硬件基础层）

从现有 `4-ascend-torch.dockerfile` 拆出 CANN 安装部分（builder stage + runtime stage 的 CANN 相关）：

```dockerfile
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG CANN_VERSION=place_holder
ARG PACKAGE_SUFFIX=_linux-${TARGETARCH}.run
ARG CANN_PREFIX="Ascend-cann-"

COPY tmp/cann_common/${CANN_VERSION}/${TARGETARCH}/${CANN_PREFIX}*${PACKAGE_SUFFIX} /tmp/cann/

RUN set -eux; \
    cd /tmp/cann; \
    install_run() { \
      local run_path="$1"; shift; \
      test -f "$run_path"; \
      bash "$run_path" --install --force --nox11 --quiet --install-for-all "$@"; \
    }; \
    install_run "Ascend-cann-toolkit_${CANN_VERSION}_linux-${TARGETARCH}.run"; \
    export ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest; \
    export ASCEND_NNAE_HOME=/usr/local/Ascend/ascend-toolkit/latest; \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh; \
    install_run "Ascend-cann-nnal_${CANN_VERSION}_linux-${TARGETARCH}.run"; \
    rm -rf /tmp/cann

# CANN 大目录拆分以优化层大小 (保持现有逻辑)
RUN set -eux; \
    cann_root="/usr/local/Ascend/cann-${CANN_VERSION}"; \
    split_root="/tmp/cann-layer-split"; \
    mkdir -p "${split_root}/opp" "${split_root}/tools"; \
    find "${cann_root}/opp" -mindepth 1 -maxdepth 1 -print0 | while IFS= read -r -d '' path; do \
      mv "${path}" "${split_root}/opp/"; \
    done; \
    find "${cann_root}/tools" -mindepth 1 -maxdepth 1 -print0 | while IFS= read -r -d '' path; do \
      mv "${path}" "${split_root}/tools/"; \
    done; \
    rmdir "${cann_root}/opp" "${cann_root}/tools"

### runtime stage
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG TARGETARCH
ARG DEST_IMAGE=place_holder
ARG AUTHOR=place_holder
ARG CANN_VERSION=place_holder
ARG MAMBA_ENV=ascend-torch
ARG PYTHON_VERSION=place_holder

ENV WORKSPACE=/workspace

# 创建 conda env
RUN mamba create -n ${MAMBA_ENV} python=${PYTHON_VERSION} -y && \
    materialize_conda_env_hooks.sh "${MAMBA_ENV}" && \
    mamba clean -a -y && \
    find /opt/mamba/envs/"${MAMBA_ENV}" -type l -exec sh -c 'for f do t=$(readlink -f "$f"); [ -f "$t" ] && cp --remove-destination "$t" "$f"; done' _ {} +

# CANN 环境变量设置 (保持现有)
RUN mkdir -p /usr/local/Ascend /etc/Ascend && \
    echo "Install_Path=/usr/local/Ascend" > /etc/Ascend/ascend_cann_install.info && \
    INFO=Toolkit_InstallPath=/usr/local/Ascend/cann-${CANN_VERSION} && \
    echo ${INFO} >> /etc/Ascend/ascend_cann_install.info && \
    echo 'export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH' >> ~/.bashrc && \
    echo 'export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH' >> ~/.bashrc && \
    echo 'source /usr/local/Ascend/ascend-toolkit/set_env.sh' >> ~/.bashrc && \
    echo 'source /usr/local/Ascend/nnal/atb/set_env.sh' >> ~/.bashrc && \
    echo 'export PATH=/opt/mamba/envs/ascend-torch/bin:$PATH' >> ~/.bashrc

# 复制 CANN 相关文件
RUN mkdir -p /usr/local/Ascend/ascend-toolkit /usr/local/Ascend/cann-${CANN_VERSION} /usr/local/Ascend/nnal /etc/Ascend
COPY --from=builder /usr/local/Ascend/ascend-toolkit /usr/local/Ascend/ascend-toolkit
COPY --from=builder /usr/local/Ascend/cann-${CANN_VERSION}/ /usr/local/Ascend/cann-${CANN_VERSION}/
COPY --from=builder /tmp/cann-layer-split/tools /usr/local/Ascend/cann-${CANN_VERSION}/tools
COPY --from=builder /tmp/cann-layer-split/opp /usr/local/Ascend/cann-${CANN_VERSION}/opp
COPY --from=builder /usr/local/Ascend/nnal /usr/local/Ascend/nnal
COPY --from=builder /etc/Ascend /etc/Ascend
RUN ln -s /usr/local/Ascend/cann-${CANN_VERSION} /usr/local/Ascend/cann

# CANN 环境变量
ENV ASCEND_TOOLKIT_HOME=/usr/local/Ascend/ascend-toolkit/latest
ENV LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/common/:/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH \
    LD_LIBRARY_PATH=${ASCEND_TOOLKIT_HOME}/lib64:${ASCEND_TOOLKIT_HOME}/lib64/plugin/opskernel:${ASCEND_TOOLKIT_HOME}/lib64/plugin/nnengine:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe/op_tiling:$LD_LIBRARY_PATH \
    PYTHONPATH=${ASCEND_TOOLKIT_HOME}/python/site-packages:${ASCEND_TOOLKIT_HOME}/opp/built-in/op_impl/ai_core/tbe:$PYTHONPATH \
    PATH=${ASCEND_TOOLKIT_HOME}/bin:${ASCEND_TOOLKIT_HOME}/compiler/ccec_compiler/bin:$PATH \
    ASCEND_OPP_PATH=${ASCEND_TOOLKIT_HOME}/opp \
    ATB_HOME_PATH=/usr/local/Ascend/nnal/atb/latest/atb/cxx_abi_0

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
```

#### 5d. 修改 `dockerfiles/4-ascend-torch.dockerfile`（NPU Python 依赖层）

移除 CANN 安装部分，仅保留 Python 依赖安装。base 从 `2-python` 改为 `3-cann`。保持 builder+runtime 两阶段：

```dockerfile
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG MAMBA_ENV=ascend-torch
ARG TORCH_VERSION=place_holder
ARG TORCH_NPU_VERSION=place_holder
ARG TORCHVISION_VERSION=place_holder
ARG DIFFUSERS_VERSION=place_holder
ARG MINDSTUDIO_JUPYTER_VERSION=place_holder
ARG ONNXRUNTIME_CANN_VERSION=place_holder
ARG TORCHCODEC_VERSION=place_holder
ARG YUNCHANG_VERSION=place_holder
ARG AUDIOTOOLS_VERSION=place_holder
ARG TRITON_ASCEND_VERSION=place_holder
ARG DEVICE=place_holder
ARG SCENARIO=data

SHELL ["mamba","run","-n","ascend-torch","/bin/bash", "-o", "pipefail", "-c"]

ENV REQUIREMENTS_DIR=/tmp/requirements
RUN mkdir -p ${REQUIREMENTS_DIR}

COPY config/requirements/common/* ${REQUIREMENTS_DIR}/
COPY config/requirements/4-ascend-torch/* ${REQUIREMENTS_DIR}/
# PyTorch CPU wheels (用于 --find-links)
COPY tmp/torch/${TORCH_VERSION}/${TARGETARCH}/*.whl /tmp/pip/
COPY tmp/torchvision/${TORCHVISION_VERSION}/${TARGETARCH}/*.whl /tmp/pip/
COPY tmp/torchaudio/${TORCH_VERSION}/${TARGETARCH}/*.whl /tmp/pip/
COPY tmp/diffusers/${DIFFUSERS_VERSION}/*.whl /tmp/pip/
# NPU 源码构建 whl
COPY tmp/onnxruntime_cann/${ONNXRUNTIME_CANN_VERSION}/${TARGETARCH}/*.whl /tmp/
COPY tmp/torch_npu/${TORCH_NPU_VERSION}/${TARGETARCH}/*.whl /tmp/
COPY tmp/mindstudio_jupyter/${MINDSTUDIO_JUPYTER_VERSION}/${TARGETARCH}/*.whl /tmp/
COPY tmp/torchvision_npu/${TORCHVISION_VERSION}/${TARGETARCH}/*.whl /tmp/
COPY tmp/torchcodec/${TORCHCODEC_VERSION}/${TARGETARCH}/*.whl /tmp/
COPY tmp/yunchang/${YUNCHANG_VERSION}/yunchang-*.whl /tmp/
COPY tmp/audiotools/${AUDIOTOOLS_VERSION}/descript_audiotools-*.whl /tmp/
COPY tmp/triton_ascend/${TRITON_ASCEND_VERSION}/${TARGETARCH}/*.whl /tmp/
COPY scripts/install_wheels.sh /usr/local/bin/install_wheels.sh

RUN chmod +x /usr/local/bin/install_wheels.sh && \
    # 先安装 PyTorch CPU 基础(从 /tmp/pip/ --find-links)
    uv pip install -r ${REQUIREMENTS_DIR}/data-npu.txt \
        --find-links /tmp/pip --prerelease=allow --no-cache-dir && \
    uv cache clean && rm -rf /tmp/pip && \
    # 安装其余数据场景依赖(本地whl + PyPI包)
    install_wheels.sh ${REQUIREMENTS_DIR} ${SCENARIO} npu ${DEVICE}

RUN mkdir -p ${WORKSPACE}

### runtime stage — 仅拷贝安装结果，不含 whl 源文件和 uv cache
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}

ARG DEST_IMAGE=place_holder \
    AUTHOR=place_holder

COPY --from=builder /opt/mamba/envs/ascend-torch /opt/mamba/envs/ascend-torch
COPY --from=builder ${WORKSPACE} ${WORKSPACE}

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
```

**注意**：
- CANN 已在 `3-cann` 层安装（含 builder+runtime），本层的 runtime stage `FROM ${BASE_IMAGE}` 继承 `3-cann` 的 runtime 镜像，已包含 CANN 环境变量和 `/usr/local/Ascend` 目录
- builder 阶段在继承的 `ascend-torch` conda env 中追加安装 Python 包
- runtime 阶段仅 COPY 更新后的 conda env 目录，不携带 whl 源文件和 uv cache，控制镜像体积
- `SCENARIO` 构建参数控制安装哪个场景的依赖（data/train/infer），默认 data

#### 5e. 修改 `dockerfiles/5-ascend-mind.dockerfile`（训练场景层）

```dockerfile
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE} AS builder

ARG TARGETARCH
ARG DEST_IMAGE=place_holder
ARG AUTHOR=place_holder
ARG MAMBA_ENV=place_holder
ARG PYTHON_VERSION=place_holder
ARG MINDSPEED_VERSION=place_holder
ARG MINDSPEED_CORE_VERSION=place_holder
ARG MINDIE_VERSION=place_holder
ARG SCENARIO=train

SHELL ["mamba", "run", "-n", "ascend-torch", "/bin/bash", "-c"]

COPY config/requirements/common/* ${REQUIREMENTS_DIR}/
COPY config/requirements/5-ascend-mind/* ${REQUIREMENTS_DIR}/
COPY tmp/mindie_sd/${MINDIE_VERSION}/${TARGETARCH}/mindiesd-*.whl /tmp/
COPY tmp/mindspeed/${MINDSPEED_CORE_VERSION}/mindspeed-*.whl /tmp/
COPY tmp/mindspeed_mm/${MINDSPEED_VERSION}/mindspeed_mm-*.whl /tmp/
COPY scripts/install_wheels.sh /usr/local/bin/install_wheels.sh

RUN chmod +x /usr/local/bin/install_wheels.sh && \
    export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH && \
    export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH && \
    source /usr/local/Ascend/ascend-toolkit/set_env.sh && \
    install_wheels.sh ${REQUIREMENTS_DIR} ${SCENARIO} npu ${DEVICE}
RUN chmod 640 /opt/mamba/envs/ascend-torch/lib/python${PYTHON_VERSION}/site-packages/mindiesd/plugin/libPTAExtensionOPS.so

### runtime
ARG BASE_IMAGE=place_holder
FROM ${BASE_IMAGE}
ARG DEST_IMAGE=place_holder
ARG AUTHOR=place_holder
COPY --from=builder /opt/mamba/envs/ascend-torch /opt/mamba/envs/ascend-torch

LABEL name="${DEST_IMAGE}" \
      authors="${AUTHOR}"
```

- **取消 symlink**：不再创建 `ascend-mind → ascend-torch`

#### 5f. 修改 `dockerfiles/9-ascend-infer.dockerfile`（推理场景层）

类似 5e 的改造模式，使用 `install_wheels.sh` 统一安装。
- mooncake native 库安装、vllm-ascend 的 triton patch 等特殊步骤保持在内联 RUN 中
- **取消 symlink**：不再创建 `ascend-infer → ascend-torch`

---

### 变更 6: 构建系统适配

#### 6a. `config/layers/gpu.json`

```json
[
    {
        "index": 3,
        "name": "cuda",
        "type": "gpu",
        "release_image": false,
        "tag": "${DOCKER_TAG:-}",
        "base": { "index": 2, "tag": "${DOCKER_TAG:-}" },
        "arg": { "PYTHON_VERSION": "${PYTHON_VERSION:-3.13}" }
    },
    {
        "index": 4,
        "name": "gpu-python-deps",
        "type": "gpu",
        "release_image": false,
        "tag": "${DOCKER_TAG:-}",
        "base": { "index": 3, "tag": "${DOCKER_TAG:-}" },
        "arg": {
            "PYTHON_VERSION": "${PYTHON_VERSION:-3.13}",
            "AUDIOTOOLS_VERSION": "${AUDIOTOOLS_VERSION:-latest}",
            "SCENARIO": "${SCENARIO:-data}"
        }
    }
]
```

#### 6b. `config/layers/npu.json`

新增 index 3 `cann`，修改 index 4 的 base 从 2 改为 3（index 5-10 不变）：

```json
[
    {
        "index": 3,
        "name": "cann",
        "type": "npu",
        "release_image": false,
        "tag": "${DOCKER_TAG:-}",
        "base": { "index": 2, "tag": "${DOCKER_TAG:-}" },
        "arg": {
            "CANN_VERSION": "${CANN_VERSION:-9.0.0}",
            "PYTHON_VERSION": "${PYTHON_VERSION:-3.13}",
            "MAMBA_ENV": "${MAMBA_ENV:-ascend-torch}"
        },
        "device_variant": false
    },
    {
        "index": 4,
        "name": "ascend-torch",
        "type": "npu",
        "release_image": false,
        "tag": "${DOCKER_TAG:-}",
        "base": { "index": 3, "tag": "${DOCKER_TAG:-}" },
        "arg": {
            "MAMBA_ENV": "${MAMBA_ENV:-ascend-torch}",
            "PYTHON_VERSION": "${PYTHON_VERSION:-3.13}",
            "SCENARIO": "${SCENARIO:-data}"
        },
        "device_variant": false
    }
    // ... index 5-10 保持不变
]
```

#### 6c. `build_system/config/loader.py`

- `LAYER_FILES` 字典无需改动
- `_final_layer_for_type` 按 type 过滤逻辑无需改动
- `load_build_config` 中 target 推导逻辑无需改动

#### 6d. `build_system/core/context.py`

- `expand_target_final_layers` 反向追溯 base 链逻辑无需改动
- NPU target `final_layers=[10]` → 展开为 `1,2,3,4,5,6,7,8,9,10`（自动包含新增的 index 3 cann，跳过 GPU 的 3,4）
- GPU target `final_layers=[4]` → 展开为 `1,2,3,4`

#### 6e. `config/artifacts/` 目录调整

- 新建：`config/artifacts/3-cann/download.json` — 迁移 `cann_common` 从 `4-ascend-torch/download.json`
- 修改：`config/artifacts/4-ascend-torch/download.json` — 移除 `cann_common`，保留 `torch_npu`/`torch`/`torchvision`/`torchaudio`/`torchcodec`/`diffusers`/`triton_ascend`/`mindstudio_jupyter`
- 重命名/拆分：`config/artifacts/3-cuda-torch/` → `config/artifacts/3-cuda/`（空）和 `config/artifacts/4-gpu-python-deps/build.json`（audiotools）
- `config/artifacts/4-ascend-torch/build.json` — 保留所有源码构建（均为 Python wheel，属于 python-deps 层）
- index 5-10 对应的 `config/artifacts/` 目录不变

---

### 变更 7: 测试更新

#### `test/test_build_script.py`
- 更新检查 requirements 文件名的测试用例：从 `npu-core.txt` 等改为 `data-common.txt` / `train-npu.txt` 等
- 新增测试：验证 `scripts/install_wheels.sh` 存在且可执行
- 新增测试：验证 GPU 和 NPU 的 requirements 文件结构对等（都有 data/train/infer 三个场景）
- 新增测试：验证 NPU target 展开包含 index 3 (cann) 和 index 4 (ascend-torch)，最终层为 10
- 新增测试：验证 GPU target 展开为 1,2,3,4
- 保持测试：CANN 从本地 .run 安装、PyTorch CPU 索引、torch_npu 从本地 wheel 安装等不变量

---

### 变更 8: 构建系统重构 — 支持跨 type index 复用

**目标**：将构建系统的层标识从"裸 index"升级为 `(layer_type, index)` 复合标识，使 GPU 和 NPU 各自维护独立的 index 序列。

#### 8a. 核心标识升级 — `build_system/core/context.py`

**`get_config(index, layer_type=None)`**：
- 当 `layer_type` 提供时，按 `(type, index)` 复合匹配
- 当 `layer_type=None` 时，保留旧行为（向后兼容，但打 deprecation warning）

**`build_dependencies(layer_type=None)`**：
- key 从 `str(index)` 改为 `f"{layer_type}:{index}"`（或 `(layer_type, index)` 元组）
- 只包含指定 type 的层（common 层共享给所有 type）

**`all_indices(layer_type=None)`**：
- 当提供 `layer_type` 时，只返回该 type（含 common）的 index
- 不提供时返回复合标识列表 `["common:1", "common:2", "gpu:3", "gpu:4", "npu:3", "npu:4", ...]`

**`expand_target_final_layers(final_layers, layer_type)`**：
- `final_layers` 和 `build_dependencies` 使用复合标识
- `all_indices(layer_type)` 按指定 type 过滤

**其他方法**：`has_device_variant`, `device_variant_indices`, `release_indices`, `build_arg_chain`, `get_device_build_params`, `prepare_steps` 全部增加 `layer_type` 参数并透传给 `get_config`。

#### 8b. 配置校验 — `build_system/config/validator.py`

- index 唯一性校验从全局改为按 type 分组：每个 type 内 index 唯一，跨 type 允许重复
- release 层校验改为每个 type 唯一
- 依赖图校验改为按 type 分组建图，parent 引用必须在同一 type 内（common 层可被所有 type 引用）

#### 8c. 镜像规划 — `build_system/planning/image.py`

- `get_base_image`, `get_dest_image`, `prepare_dockerfile`, `registry_cache_ref`, `log_filename`, `create_image_build_plan` 全部增加 `layer_type` 参数
- `registry_cache_ref` 的 tag 加入 type 区分，避免跨 type cache ref 冲突
- `get_base_image` 中 `index == 1` 的根层判断改为 `(layer_type, 1)` 或通用 "无 base 的层" 判断

#### 8d. 依赖排序 — `build_system/planning/dependencies.py`

- `topological_sort_with_levels(targets, context, layer_type)` — targets 使用复合标识
- `classify_images_by_device(targets, devices, context, layer_type)` — 透传 type

#### 8e. 执行调度 — `build_system/execution/runner.py`

- `prepare_environment`, `build_single_image`, `write_ascend_install_md` 增加 `layer_type` 透传
- `write_ascend_install_md` 中层比较从 `layer["index"] == build_params.get("index")` 改为复合标识比较

#### 8f. 发布层 — `build_system/execution/release.py`

- `release_image_name(context, layer_type)` — `release_indices(layer_type)` 按 type 过滤

#### 8g. CLI — `build_system/cli/build.py` 和 `build_system/cli/cache.py`

- `prepare_build_targets` 中的 target 展开结果携带 type 信息
- `artifact_prepare_tasks`, `prepare_artifacts`, `dry_run_plan`, `source_artifact_environment` 透传 type
- `cli/cache.py` 中 `list_prepare_artifacts` 和 `prepare_steps` 调用透传 type

#### 8h. Artifact 准备 — `build_system/artifacts/metadata.py` 和 `prepare.py`

- `list_prepare_artifacts(index, layer_type, ...)` — 按 `(type, index)` 查找层配置
- `_layer_config_for_index(index, layer_type)` — 同上
- `prepare_build_dependencies(index, layer_type, ...)` — 透传 type

#### 8i. 配置加载 — `build_system/config/loader.py`

- `_final_layer_for_type` 返回值携带 type 信息（返回 `[(type, index)]` 而非 `[index]`）
- `load_build_config` 中 `targets.gpu.final_layers` 和 `targets.npu.final_layers` 存储 `[(type, index)]`

**重构策略**：采用渐进式重构，先建立复合标识基础设施（8a+8b），再逐层向外扩散（8c→8d→8e→8f→8g→8h→8i）。每一步完成后运行 `python test/test_build_script.py` 验证不破坏现有行为。

---

## 假设与决策

### 假设
1. **GPU 拆分为 2 层**：`3-cuda`（CUDA toolkit）+ `4-gpu-python-deps`（Python 场景依赖）
2. **NPU 拆分为 2 层**：`3-cann`（CANN toolkit）+ `4-ascend-torch`（Python 场景依赖，原 layer 4 拆分）
3. **跨 type index 复用**：GPU 和 NPU 各有 index 3,4，通过重构构建系统支持 `(layer_type, index)` 复合标识
4. **NPU index 5-10 不变**：无需平移，减少大量重命名工作
5. **共享文件去重用 -r 引用**：`4-gpu-python-deps/data-common.txt` 通过 `-r ../4-ascend-torch/data-common.txt` 引用
6. **设备独有文件允许为空**：`data-npu-a2.txt` 等如无设备独有依赖，创建带注释的占位文件
7. **install_wheels.sh 放在 scripts/ 目录**：所有 Dockerfile 通过 `COPY scripts/install_wheels.sh` 引入
8. **torch_npu 的 --no-deps 特殊处理**：在 install_wheels.sh 中通过识别 wheel 文件名模式(torch_npu-*)做特殊处理
9. **mooncake native 库安装保持内联**：非 Python wheel 的 native 库安装不在 install_wheels.sh 职责范围内
10. **layer 10 的 pip freeze 输出**：改为只生成 `ascend-torch.txt` 单个快照文件
11. **SCENARIO 构建参数**：通过 `--build-arg SCENARIO=data|train|infer` 控制每层安装哪个场景的依赖

### 决策
1. **硬件基础层与 Python 依赖层分离**：CUDA/CANN 安装稳定少变，拆分后 Python 依赖可独立重建，提升缓存命中率
2. **场景划分优先于功能划分**：数据/训练/推理三场景是顶层维度，硬件类型(GPU/NPU)是第二层维度，设备类型(A2/A3/A5)是第三层维度
3. **install_wheels.sh 按场景+硬件+设备自动选择文件**：调用方只需传 `data npu a2`，脚本自动加载 data-common.txt → data-npu.txt → data-npu-a2.txt
4. **NPU 三环境合并不改变层定义**：layer 5/9 仍然是独立的镜像层，只是共享同一个 conda env，不再做 symlink
5. **重构构建系统支持跨 type index 复用**：而非通过 NPU 全链 index 平移规避问题，使 GPU 和 NPU index 语义对等，构建系统更健壮

---

## 验证步骤

### 1. 语法验证
```bash
python -m py_compile build_system/artifacts/manager.py build_system/execution/runner.py build_system/planning/image.py build_system/cli/build.py
```

### 2. 单元测试
```bash
python test/test_build_script.py
```

### 3. Dry-run 构建计划验证
```bash
# NPU target 展开正确 (应包含 1,2,3,4,5,6,7,8,9,10)
python -m build_system.cli.build --dry-run --target npu --device a2

# GPU target 展开正确 (应包含 1,2,3,4)
python -m build_system.cli.build --dry-run --target gpu
```

### 4. Dockerfile 不变量检查
- NPU `3-cann.dockerfile` 中 CANN 从 `tmp/cann_common/` 本地 .run 安装，无 apt
- NPU `4-ascend-torch.dockerfile` 中 PyTorch 索引仍为 CPU
- `torch_npu` 从 `tmp/torch_npu/` 本地 wheel 安装（--no-deps）
- `cann_device_ops` 从 `tmp/cann_device_ops/` 本地 .run 安装
- GPU `3-cuda.dockerfile` 中 CUDA 从 apt 安装
- GPU `4-gpu-python-deps.dockerfile` 中 PyTorch 索引为 CUDA
- 无散落的 `x86_64 -> amd64` 架构分支

### 5. requirements 文件结构检查
- `config/requirements/4-ascend-torch/` 下有 data-common/data-npu/data-npu-a2/a3/a5.txt
- `config/requirements/4-gpu-python-deps/` 下有 data-common(-r引用)/data-gpu.txt
- `config/requirements/5-ascend-mind/` 下有 train-common/train-gpu/train-npu/train-npu-a2/a3/a5.txt
- `config/requirements/9-ascend-infer/` 下有 infer-common/infer-gpu/infer-npu/infer-npu-a2/a3/a5.txt
- 共享文件通过 `-r` 引用，无重复维护

### 6. 缓存复用验证
```bash
# 列出所需缓存产物，确认 GPU 和 NPU 的共享 artifact 被正确识别
./cache.sh --list --target npu --device a2
./cache.sh --list --target gpu
```

### 7. 层依赖链验证
- NPU: `3-cann` base=`2-python`, `4-ascend-torch` base=`3-cann`, `5-ascend-mind` base=`4-ascend-torch`, ..., `10-ascend-latest` base=`9-ascend-infer`
- GPU: `3-cuda` base=`2-python`, `4-gpu-python-deps` base=`3-cuda`

### 8. 跨 type index 复用验证
- `get_config(3, layer_type="gpu")` 返回 cuda 层，`get_config(3, layer_type="npu")` 返回 cann 层
- `build_dependencies(layer_type="gpu")` 和 `build_dependencies(layer_type="npu")` 返回独立的依赖图
- `expand_target_final_layers(["10"], "npu")` 展开为 `1,2,3,4,5,6,7,8,9,10`
- `expand_target_final_layers(["4"], "gpu")` 展开为 `1,2,3,4`

---

## 实施顺序建议

1. **重构构建系统支持跨 type index 复用**（变更8）— 基础设施，必须先完成
   - 8a+8b: 核心标识升级 + 配置校验
   - 8c→8i: 逐层向外扩散
   - 每步运行 `python test/test_build_script.py` 验证
2. **创建新 requirements 文件结构**（变更2）— 可独立验证
3. **创建 install_wheels.sh 脚本**（变更3）— 独立文件
4. **拆分 NPU 原 layer 4 → 3-cann + 4-ascend-torch**（变更1+5c+5d）
5. **拆分 GPU 原 layer 3 → 3-cuda + 4-gpu-python-deps**（变更1+5a+5b）
6. **改造 NPU 三环境合并 + 训练/推理层安装模式**（变更4+5e+5f）
7. **更新 config/layers JSON + config/artifacts**（变更6）
8. **更新测试**（变更7）
9. **端到端验证**（验证步骤）

---

## 风险与缓解

| 风险 | 缓解 |
|------|------|
| 构建系统重构范围大，可能引入回归 | 渐进式重构，每步运行测试；先建立复合标识基础设施再向外扩散 |
| 裸 index 调用点遗漏，未传入 layer_type | 全量搜索 `get_config`, `build_dependencies`, `all_indices` 等方法的调用点，逐一核对 |
| 依赖重组导致版本冲突 | 重组时保持所有包版本号不变，仅移动文件归属 |
| install_wheels.sh 中 torch_npu --no-deps 遗漏 | 脚本中显式识别 torch_npu wheel 并用 --no-deps |
| GPU 共享文件 -r 引用路径错误 | 使用相对路径 `../4-ascend-torch/data-common.txt`，测试验证 |
| symlink 取消后用户习惯 break | 在 release notes 中说明，提供 `conda activate ascend-torch` 替代 |
| 设备独有文件为空导致 install_wheels.sh 报错 | 脚本中 `[ -f ]` 检查，空文件自动跳过 |
| CANN 层拆分后环境变量丢失 | `3-cann.dockerfile` 中完整设置所有 CANN 环境变量，验证子层继承 |
| builder/runtime 两阶段中 COPY conda env 目录过大 | conda env 只含 site-packages，不含 CANN 大目录（CANN 在独立层）；每层只 COPY 增量变化 |
| registry cache ref 跨 type 冲突 | `registry_cache_ref` 的 tag 加入 type 区分 |
