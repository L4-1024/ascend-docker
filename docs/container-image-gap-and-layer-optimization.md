# 历史容器与 Dockerfile 对应关系及分层优化分析

> 状态说明：本文是一次基于旧运行容器的诊断记录，用于保留问题来源、排查方法和优化思路。当前工程已经把 CANN common 放在共享 `4-ascend-torch`，把设备 ops 放到 `8-ascend-device`，把推理层放到 `9-ascend-infer`，最终 release patch 放到 `10-ascend-latest`；第 10 层也负责刷新 `/etc/Ascend/image.info`、`/opt/ascend_install.md` 并集中导出三个环境的最终 requirements 快照。因此下文提到的旧层号和已修复问题应按“历史诊断”理解，当前事实以 `README.md`、`docs/ARCHITECTURE.md`、`docs/BUILD_GUIDE.md` 和 Dockerfile 为准。

## 结论摘要

本次历史分析的运行容器是一个 `amd64`、A2、`v4.0` 系列镜像环境。镜像内 `/opt/ascend_install.md` 指向最终发布镜像 `swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.0`，并且已经存在 `ascend-torch`、`ascend-mind`、`ascend-infer` 三个 conda 环境和当时的 latest freeze 快照。

整体上，Ubuntu 24.04、Python 3.13.13、uv 0.9.13、CANN 9.0.0、CPU PyTorch 2.11.0、torch-npu 2.11.0rc3、triton-ascend 3.2.1、vLLM Ascend 0.19.1 系列等主版本与当时 Dockerfile / artifact 配置基本对应。历史不对应点不是核心软件缺失，而是镜像元数据和层边界设计存在偏差：`/etc/Ascend/image.info` 停留在 `ascend-runtime-base-a2:v4.0`，未反映最终 release 镜像；推理层 workspace 目标目录命名不一致；最终 shell 默认只把 `ascend-torch` 放入 PATH，而不是最终发布层对应的 `ascend-infer`。当前工程已将最终元数据刷新收口到 `10-ascend-latest`，并将推理软件 workspace 入口改为 site-packages 软链接。

当前最大体积风险集中在四类内容：CANN/NNAL 约 9.8G，三个 conda 环境合计约 13.4G，`/workspace` 约 2.8G，Node/Rust/agent/root cache 约数 GB。三个 conda 环境中大量文件并未通过 hardlink 共享，同名的 `torch/lib/libtorch_cpu.so` 在三个环境里 inode 不同、link count 为 1，因此最终镜像文件系统层面存在真实重复。优化优先级应该从“拆小 COPY/RUN 层”和“减少跨环境重复”两条线同时推进。

## 证据范围与限制

本分析使用了当前容器内可见文件系统、Dockerfile、配置文件和镜像内导出的 freeze 快照。容器内 `docker` 实际是 podman 兼容 CLI，`podman images` 没有本地镜像记录；运行容器的 registry manifest、真实压缩 layer digest 和每层压缩大小没有在容器内可直接获取。因此本文对“哪些层可能过大”的判断来自 Dockerfile COPY/RUN 边界和容器内目录体积，是高可信的风险定位，但不是 registry history 的精确 layer size 报表。

建议后续在构建机或 registry 可访问环境补充：

```bash
docker buildx imagetools inspect swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.0
docker history --no-trunc swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.0
regctl image manifest swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.0 --platform linux/amd64
regctl blob get <image> <layer-digest> >/dev/null
```

## 当前容器指纹

| 项 | 当前容器证据 | 预期来源 |
| --- | --- | --- |
| OS | Ubuntu 24.04 LTS | `dockerfiles/1-ubuntu.dockerfile` 基于 Ubuntu 24.04 base |
| 架构 | `linux/amd64` | `TARGETARCH=amd64` |
| 设备 | A2 | `/opt/ascend_install.md` 镜像链为 `*-a2:v4.0` |
| Python | 3.13.13 | `config/layers/npu.json` 默认 `PYTHON_VERSION=3.13` |
| uv | 0.9.13 | `dockerfiles/1-ubuntu.dockerfile` / `config/artifacts/1-ubuntu` |
| CANN | 9.0.0 | `config/artifacts/4-ascend-torch/download.json` |
| conda env | `ascend-torch`、`ascend-mind`、`ascend-infer` | 当前 layer 4/5/9 |
| freeze 快照 | `ascend-torch.txt`、`ascend-mind.txt`、`ascend-infer.txt` | 当前 layer 10 集中导出最终状态 |
| 镜像记录 | `/opt/ascend_install.md` 指向最终 `ascend-a2-ubuntu:v4.0` | build metadata |
| 历史镜像标识异常 | `/etc/Ascend/image.info` 曾停留在 `ascend-runtime-base-a2:v4.0` | 当前第 10 层刷新最终 `cache/image.info` |

## 与 Dockerfile 预期的对应情况

### 已对应的内容

`1-ubuntu` 的基础工具链基本对应。容器中存在 `/usr/local/bin/start.sh`，`/etc/containers/storage.conf` 使用 `vfs`，Docker/Podman registry mirror 配置存在，`/usr/share/node-linux-amd64`、`/usr/share/rust`、`uv` 都已安装。`/opt/apt_packages.txt` 也按 Dockerfile 导出。

`2-python` 的 Miniforge/Python 基础对应。`/opt/mamba` 存在，base Python 为 3.13.13，`~/.condarc` 配置了清华 conda channel，`~/.config/uv/uv.toml` 包含华为云 PyPI、清华、阿里和 PyTorch CPU index。

`4-ascend-torch` 的 CANN 和 NPU Python 栈基本对应。容器中 `/usr/local/Ascend/cann-9.0.0`、`/usr/local/Ascend/nnal`、`ascend-toolkit/latest -> /usr/local/Ascend/cann` 存在；`ascend-torch` 中 PyTorch 是 `2.11.0+cpu`，`torch_npu` 是 `2.11.0rc3`，符合 NPU 镜像使用 CPU PyTorch、单独安装 torch-npu 的约束。

`5-ascend-mind` 的训练/框架环境对应。`ascend-mind` 克隆自 `ascend-torch`，并额外包含 `mindspeed==0.12.1`、`mindspeed-mm==0.1`、`mindiesd==3.0.0`。

当时的推理环境和 latest 发布层也已经存在。当前工程中推理基线位于 `9-ascend-infer`，最终 release patch 位于 `10-ascend-latest`。历史容器的 `ascend-infer` 中有 `vllm==0.19.1+empty`、`vllm-ascend==0.19.1rc2.dev0+gda421afad.d20260519`、`sglang==0.5.11`、`triton==3.2.0`、`triton-ascend==3.2.1+git2badfc89`。

### 不对应或弱对应点

| 优先级 | 现象 | 证据 | 影响 | 建议 |
| --- | --- | --- | --- | --- |
| 已收口 | `/etc/Ascend/image.info` 停留在 runtime-base | 历史容器文件内容为 `swr.../ascend-runtime-base-a2:v4.0`，但 `/opt/ascend_install.md` 指向最终 `ascend-a2-ubuntu:v4.0` | 运行时自检、镜像溯源、用户排障会误判当前镜像层级 | 当前第 10 层统一写入最终镜像坐标 |
| 已收口 | 推理层 workspace 目标目录命名不一致 | 历史 Dockerfile 安装到 `$WORKSPACE/vllm_ascend`，runtime COPY 却写 `$WORKSPACE/vllm-ascend` | COPY 源路径与安装目标不一致，且重复安装会增加层体积 | 当前 `9-ascend-infer` 使用 site-packages 软链接保留 `/workspace/vllm`、`/workspace/vllm-ascend`、`/workspace/sglang` 等入口 |
| 中 | 默认交互环境 PATH 指向 `ascend-torch`，不是最终 infer | `/root/.bashrc` 追加 `export PATH=/opt/mamba/envs/ascend-torch/bin:$PATH`；当前 `PATH` 没有 `ascend-infer/bin` | 用户进入最终发布镜像后直接运行 `python` 会落到 base 或 torch 环境，和“最终推理镜像”直觉不一致 | 最终 latest 层可将默认 PATH 切到 `ascend-infer`，或提供明确 profile 脚本 `activate-ascend-infer` |
| 中 | `/opt/requirements/*.txt` 中保留大量 `file:///cache/*.whl` 和 build 临时路径 | freeze 中有 `torch_npu @ file:///cache/...`、`mindstudio_insight_jupyterlab @ file:///cache/...` 等 | 这类快照不完全可复现，后续审计时容易误解为容器内仍需要 `/tmp` wheel | freeze 后处理为版本摘要，或额外导出 `pip list --format=freeze` 和 artifact manifest |
| 中 | `ascend-infer` 中 NumPy 与 lower env 不同 | `ascend-torch/mind` 为 `numpy==2.4.4`，`ascend-infer` freeze 为 `numpy==1.26.4` | 这是为了兼容的可能性较高，但会降低三环境共享度，并可能造成用户切环境行为差异 | 将其标为显式兼容决策，或者把 1.26.4 只保留在 side-by-side path，而不是覆盖 infer 主环境 |
| 低 | `/root/.ssh/authorized_keys` 权限为 `644` | Dockerfile 期望 chmod 600，但当前文件显示 `-rw-r--r--` | SSH 严格模式可能拒绝使用；也可能是运行时挂载/后处理改变 | 构建或 entrypoint 末尾重新 chmod，或在运行时检查 |

## 大层与 pull 超时风险

容器内目录体积显示，以下内容是 pull 慢和网络超时的主要候选：

| 区域 | 当前体积 | 归属层 | 风险判断 |
| --- | ---: | --- | --- |
| `/usr/local/Ascend` | 9.8G | 主要 layer 4 | 最高风险。CANN toolkit、NNAL、ops、compiler、tools 被一次性 COPY 到 runtime，单层可能非常大 |
| `/usr/local/Ascend/cann-9.0.0/opp` | 5.3G | 当前 layer 8 设备层补齐 ops | device ops 和 built-in ops 是 CANN 最大块；当前工程已将设备 ops 从共享 CANN 层抽离 |
| `/usr/local/Ascend/cann-9.0.0/tools` | 1.9G | layer 4 | compiler/profiler/debug/tools 类内容很重，训练/推理运行时不一定都需要 |
| `/usr/local/Ascend/nnal` | 1.1G | layer 4 | ATB/NNAL 公共运行库，大但共享价值高 |
| `/opt/mamba/envs/ascend-torch` | 4.3G | layer 4 | PyTorch、media、modeling、dev/eval 工具混在一个环境，层很大 |
| `/opt/mamba/envs/ascend-mind` | 4.2G | layer 5 | 从 torch clone 后整环境复制，重复 torch/torch-npu/transformers/opencv/ray 等 |
| `/opt/mamba/envs/ascend-infer` | 4.9G | 当前 layer 9 | 从 torch clone 后整环境复制，再加 triton/vllm/sglang，重复更明显 |
| `/workspace` | 2.8G | layer 7/8 | 第三方 repo、multi-version 包、target install 包混在 workspace，下游用户即使只推理也必须拉取 |
| `/usr/share/rust` | 1.7G | layer 1 | 构建工具链放在基础层，所有镜像都必须携带 |
| `/usr/share/node-linux-amd64` | 1.3G | layer 1/6 | Node runtime + 全局 npm agent 工具很重 |
| `/root/.cache` | 3.2G | 运行容器内存在 | 可能包含运行后缓存，也可能部分来自构建遗漏；若在镜像内，应清理 |
| `/root/.npm` | 552M | layer 6 或运行后缓存 | Dockerfile 有 `npm cache clean`，但多个 npm install 后仍需要确认最终层是否残留 |

从 Dockerfile 边界看，最可能形成超大单层的是：

1. `4-ascend-torch` runtime stage 连续 COPY CANN：`ascend-toolkit`、`cann-${CANN_VERSION}`、`tools`、`opp`、`nnal`。其中 `opp` 约 5.3G，`tools` 约 1.9G，应该拆分为独立 COPY/RUN 层。
2. `4-ascend-torch` COPY 整个 `ascend-torch` env。该 env 约 4.3G，且包含 dev/eval/media/modeling 的全集。
3. `5-ascend-mind` COPY 整个 `ascend-mind` env。新增业务包本身不大，但整环境复制约 4.2G。
4. `9-ascend-infer` COPY 整个 `ascend-infer` env 和重新 COPY torch。该 env 约 4.9G，`torch` 单包约 695M。
5. `7-ascend-runtime-base` Docker-time git clone 的 `/workspace/thirdparty` 约 472M，其中 `msmodelslim` 约 390M；`/workspace/pipy-multi-version` 约 177M。
6. `6-ascend-agent` 多个 npm 全局安装分散在多个 RUN 中，会生成多个 npm/node_modules 层；如果后续更新一个工具，可能造成较差缓存复用和较多 pull 层。

### 分层 COPY 建议

短期可以不改变软件内容，只调整 COPY/RUN 边界：

1. CANN 拆层：把 `opp`、`tools`、`x86_64-linux/lib64`、`nnal`、其他小元数据分开 COPY。这样 pull 时某个 5G 层失败不必重拉整个 CANN 层，也便于 registry/BuildKit 复用未变部分。
2. CANN shared/device 拆层：把 toolkit/NNAL 放在共享层，把 device ops 独立到 device 层。当前工程已经采用 `4-ascend-torch` + `8-ascend-device` 的拆分方式，后续重点是继续控制设备层 COPY 粒度和压缩层大小。
3. conda env 拆层：至少把 base cloned env、torch 栈、media/modeling/data/dev、NPU wheel、runtime extras 分开安装，避免单个 `uv pip install`/COPY 形成多 GB 层。
4. workspace 拆层：把验证 repo、thirdparty model repo、multi-version site-packages、infer target exports 分开 COPY 或安装。`thirdparty/msmodelslim`、`Run_Benchmark`、`pipy-multi-version` 都应独立层。
5. agent 工具拆层：Node runtime、基础 npm 工具、Codex/OMX、Claude/OpenCode、Hermes 分开；同时在每个 npm 安装后清理 cache，最后做一次 `find /root -type d -name .cache` 级别的白名单清理。

## 三个环境的软件重复与共享方案

### 当前重复情况

三个 conda env 的大小分别为：

| 环境 | 大小 | 主要大包 |
| --- | ---: | --- |
| ascend-torch | 4.3G | `torch` 728M、`_polars_runtime_32` 201M、`ray` 183M、`bitsandbytes` 176M、`llvmlite` 161M、`lance` 159M、`pyarrow` 145M、`torch_npu` 118M |
| ascend-mind | 4.2G | 与 torch 基本重复，额外 `mindiesd`、`mindspeed`、`mindspeed-mm` |
| ascend-infer | 4.9G | 与 torch 基本重复，额外 `triton` 303M、`vllm_ascend` 92M、`sglang_router` 89M、`vllm/sglang` |

硬链接探针显示，三个环境中的关键文件没有共享 inode：

| 文件 | 观察 |
| --- | --- |
| `torch/__init__.py` | 三个 env inode 不同，link count 都是 1 |
| `torch/lib/libtorch_cpu.so` | 三个 env inode 不同，单文件约 446M |
| `transformers/__init__.py` | 三个 env inode 不同，link count 都是 1 |
| `numpy/__init__.py` | torch/mind 相同大小但不同 inode；infer 版本内容不同 |

这说明 `conda create --clone` 加后续 runtime `COPY` 没有在最终镜像层保留可用的硬链接共享。即便构建时 conda 使用 softlink/hardlink，跨 Docker stage COPY 后仍会被实体化为重复文件。

### 推荐共享路线

#### 路线 A：单主环境 + extras 目录

保留 `ascend-torch` 作为唯一完整 Python 环境，训练和推理差异包安装到独立 target 目录：

```text
/opt/mamba/envs/ascend-torch
/opt/ascend-extras/mind/site-packages
/opt/ascend-extras/infer/site-packages
/opt/ascend-extras/infer/bin
```

启动时通过 wrapper 设置：

```bash
PYTHONPATH=/opt/ascend-extras/infer/site-packages:$PYTHONPATH
PATH=/opt/ascend-extras/infer/bin:/opt/mamba/envs/ascend-torch/bin:$PATH
```

优点是最大限度减少 torch、torch-npu、opencv、ray、pyarrow、transformers 等重复；代价是要治理 entrypoint、console script 和包冲突。对当前镜像，`ascend-mind` 和 `ascend-infer` 大部分重复来自 base env，这条路线收益最大，预计可减少 6-8G 未压缩重复。

#### 路线 B：基于 `conda-pack` 或 prefix overlay 的派生环境

把 `ascend-torch` 作为 immutable base prefix，`ascend-mind` / `ascend-infer` 只存新增文件和覆盖文件。运行时通过 wrapper 合成 PATH/PYTHONPATH，而不是复制整个 `/opt/mamba/envs/<env>`。

优点是保留“环境”概念，用户理解成本比路线 A 低；缺点是 conda/pip 对 prefix 的可写假设较多，需要测试 console scripts、`.pth`、native so 加载。

#### 路线 C：仍保留三个 env，但在同一 final stage 内硬链接去重

在最终层运行 `rdfind` 或专用 hardlink 工具，对 `/opt/mamba/envs/ascend-*` 做相同文件 hardlink 去重：

```bash
rdfind -makehardlinks true /opt/mamba/envs/ascend-torch /opt/mamba/envs/ascend-mind /opt/mamba/envs/ascend-infer
```

这是侵入性最低的方案，当前基础层已经安装 `rdfind`。但要注意 Docker layer 压缩对 hardlink 的支持依赖 tar manifest，且不同 layer 间不能用 hardlink 共享；因此必须在最终发布层或一个统一收口层执行。它不能减少已存在下层 layer 的 registry 存储，只能减少最终导出层视角和后续层的重复。若要真正减少 registry 存储，应配合重构 layer 5/8 不再整 env COPY。

#### 路线 D：拆分 `npu.txt` 的职责

当前 `ascend-torch` 包含 media、modeling、data、dev/eval 全集，这让所有后续镜像都继承大量不是推理必需的包。建议把 NPU Python 依赖分成：

| 新层/manifest | 内容 | 适用 |
| --- | --- | --- |
| `npu-core-runtime` | torch CPU、torch-npu、CANN Python、onnxruntime-cann、基础 tokenizer/transformers | 所有 NPU |
| `npu-media-runtime` | opencv、av、imageio、decord、audio/video | 多模态/视频 |
| `npu-training` | MindSpeed、MindIE-SD、训练评估工具 | mind |
| `npu-infer-engine` | vLLM/SGLang/Triton/serving | infer |
| `npu-dev-eval` | pytest、evalscope、tensorboard、boto3、debug/dev tools | 开发镜像，不进最小 runtime |

这会比单纯 hardlink 去重更根本，因为 pull 的镜像本身少继承不需要的软件。

## 分层与共享的优先级路线图

### P0：修正明显不对应

1. 保持第 10 层统一刷新 `/etc/Ascend/image.info` 和 `/opt/ascend_install.md`，保证运行容器能准确说明自己是最终 release 镜像。
2. 保持 `9-ascend-infer.dockerfile` 中 workspace 入口为 site-packages 软链接，避免重复 target install 和命名不一致。
3. 在最终 release 层明确默认 Python 环境策略：最终镜像如果面向推理，默认 `PATH` 应优先 `ascend-infer/bin`；如果保留中性 shell，则提供显式提示脚本并更新 docs。

### P1：拆最大层，降低 pull 失败成本

1. 继续验证 CANN 公共内容和 device ops 拆层效果，确保共享 layer 在 A2/A3/A5 之间 digest 可复用，device layer 只承载必要差异。
2. `4-ascend-torch` 的 CANN COPY 拆分为 `opp`、`tools`、`lib64`、`nnal`、metadata 多个层。
3. `7-ascend-runtime-base` 中 Docker-time git clone 的 repo 改为 cache artifacts，至少把 `msmodelslim`、`Run_Benchmark`、Wan/Qwen/MOVA 拆开。
4. 检查最终镜像是否带 `/root/.cache`、`/root/.npm`、`/root/.local/share/code-server`。若这些是构建残留，必须在对应 Dockerfile 同一 RUN 内删除，避免“删除在后层但大文件仍在前层”的问题。

### P2：减少三环境重复

1. 先做实验分支：将 `ascend-mind` 从“clone full env”改成“安装 extras 到 `/opt/ascend-extras/mind`”，用 wrapper 激活。
2. 再做 `ascend-infer` extras 化，重点处理 console scripts、entrypoints、`vllm` 和 `sglang` 的 import path。
3. 如果短期不能 extras 化，至少在最终收口层运行 hardlink dedupe，并用 `du`、`find -samefile`、镜像导出 tar 验证收益。
4. 重新评估 `numpy==1.26.4` 是否必须覆盖 `ascend-infer` 主环境。若只是兼容少数工具，优先使用 `/workspace/pipy-multi-version/numpy-1.26.4`，减少和 base env 的分歧。

### P3：产品化镜像矩阵

建议最终不要只发布一个“所有软件全集”镜像，而是发布共享 base + 场景镜像：

| 镜像 | 目标 | 内容策略 |
| --- | --- | --- |
| `ascend-torch-{device}` | 基础 NPU runtime | CANN + torch/torch-npu + 最小 modeling |
| `ascend-mind-{device}` | 训练/框架 | 继承 torch + mind extras |
| `ascend-infer-{device}` | 推理服务 | 继承 torch + infer extras |
| `ascend-dev-{device}` | 开发/评测全集 | 继承所有工具、agent、eval/dev |

这样同一节点首次 pull base 后，后续拉 mind/infer 只需要拉 extras 层；用户也可以根据场景避免拉取 20G 级全集。

## 建议增加的验证命令

构建后在容器内运行：

```bash
cat /etc/Ascend/image.info
python --version
/opt/mamba/envs/ascend-torch/bin/python -c "import torch, torch_npu; print(torch.__version__)"
/opt/mamba/envs/ascend-infer/bin/python -c "import vllm, vllm_ascend, sglang; print('infer ok')"
du -xsh /usr/local/Ascend /opt/mamba/envs/* /workspace /root/.cache /root/.npm
find /opt/mamba/envs -path '*/torch/lib/libtorch_cpu.so' -exec stat -c '%n %i %h %s' {} \;
```

在构建机或 registry 侧运行：

```bash
docker buildx imagetools inspect <image>
docker history --no-trunc <image>
regctl image manifest <image> --platform linux/amd64
```

验收标准建议设置为：

- 单个压缩 layer 尽量低于 2G；超过 4G 的 layer 必须有显式豁免。
- CANN common layer 在 A2/A3/A5 之间 digest 相同，device ops layer 才允许不同。
- `ascend-mind` 和 `ascend-infer` 不再各自复制完整 torch stack，或者最终 hardlink dedupe 后关键大文件 link count 大于 1。
- 最终 release 镜像的 `/etc/Ascend/image.info`、`/opt/ascend_install.md`、`/opt/requirements/ascend-*.txt` 三者指向同一发布层级。
