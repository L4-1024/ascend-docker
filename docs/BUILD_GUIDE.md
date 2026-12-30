# 构建流程指南

## 1. 环境准备

### 1.1 安装 Docker

根据操作系统安装 Docker，参考 [Docker 官方文档](https://docs.docker.com/engine/install/)。

推荐使用 Docker 29.1.3 及以上版本：

```bash
docker --version
# 显示如下版本信息
Docker version 29.1.3, build f52814d
```

### 1.2 安装 Docker Buildx

Docker Buildx 是构建多架构镜像的必要组件：

```bash
# 安装 Docker Buildx
docker buildx install

# 验证安装
docker buildx version
```

### 1.3 配置多架构支持

注册多架构支持，通过官方镜像自动配置 binfmt_misc：

```bash
docker run --rm --privileged tonistiigi/binfmt --install all
```

### 1.4 创建 Buildx Builder 实例

```bash
# 创建并启用 Buildx Builder 实例（x86 架构）
docker buildx create \
  --name multi-arch-builder \
  --driver docker-container \
  --driver-opt "env.BUILDKIT_PROGRESS=plain" \
  --platform linux/amd64 \
  --use

# 配置 arm64 架构下的构建环境（可选）
docker buildx create --append --name multi-arch-builder --driver docker-container --driver-opt "env.BUILDKIT_PROGRESS=plain" --platform linux/arm64 ssh://root@arm

# 初始化镜像构建环境
docker buildx inspect multi-arch-builder --bootstrap
```

## 2. 构建前准备

### 2.1 克隆代码仓库

```bash
git clone https://gitcode.com/Ascend-SACT/ascend-docker.git
cd ascend-docker
```

### 2.2 配置构建参数

构建参数可以通过以下方式配置：

1. **环境变量**：设置环境变量来覆盖默认配置
2. **命令行参数**：通过构建脚本的命令行参数指定
3. **配置文件**：修改 `config/layers/*.json`、`config/manifests/*.json` 和 `config/artifacts/<layer>/{download,build}/*.json`

### 2.3 下载依赖

构建脚本会自动下载所需的依赖包，包括：

- CANN 包
- torch_npu 包
- mindstudio_jupyter 包
- 其他 Python 依赖

## 3. 构建命令

### 3.1 构建脚本使用方法

```bash
usage: build.py [-a {amd64,arm64}] [-d {a2,a3,a5,all}] [-p] [--no-parallel]
                [-w WORKERS] [--dry-run] [--force] [-h]
                [{1,2,3,4,5,6,7,8,9,10,gpu,npu} ...]

Docker 镜像批量构建脚本

positional arguments:
  {1,2,3,4,5,6,7,8,9,10,gpu,npu}
                        指定要构建的版本或公共目标，可一次指定多个，留空则默认构建 npu [1,2,4,5,6,7,8,9,10] 序列

options:
  -a {amd64,arm64}, --arch {amd64,arm64}
                        指定构建的目标架构，若不指定则使用默认多架构配置,并且推送SWR仓库; 开发环境选择amd64或者arm64
  -d {a2,a3,a5,all}, --device {a2,a3,a5,all}
                        指定设备类型，默认为 all（同时构建 a2、a3 和 a5），特殊情况可指定单个设备类型
  -p, --parallel        启用并行构建模式（默认启用），使用 --no-parallel 禁用
  --no-parallel         禁用并行构建模式，使用串行构建
  -w WORKERS, --workers WORKERS
                        并行构建的最大工作线程数，默认为2；全设备发布构建建议设置为4
  --dry-run             只输出构建计划和本地依赖准备项，不下载依赖且不执行 docker build
  --force               即使目标镜像已存在也强制重新构建
  -h, --help            显示帮助信息并退出
```

### 3.2 构建示例

#### 3.2.1 本地构建 amd64 架构的单个镜像层

```bash
python -m build_system.cli.build --arch amd64 4
```

#### 3.2.2 构建双架构（x86/arm64）镜像并推送

```bash
python -m build_system.cli.build npu
```

#### 3.2.3 构建特定设备类型的镜像

```bash
# 构建 a2 设备的镜像
python -m build_system.cli.build --device a2 npu

# 构建 a3 设备的镜像
python -m build_system.cli.build --device a3 npu

# 构建 a5 设备的镜像
python -m build_system.cli.build --device a5 npu
```

#### 3.2.4 构建指定版本的镜像

```bash
# 构建 NPU 序列所有镜像层
python -m build_system.cli.build npu

# 构建特定版本的镜像
python -m build_system.cli.build 4 5 6

# 只查看构建计划、镜像名、Dockerfile、prepare步骤和buildx命令
python -m build_system.cli.build --dry-run --device a2 --arch amd64 npu
```

## 4. 构建流程详解

### 4.1 构建步骤

1. **解析命令行参数**：解析用户指定的构建参数
2. **加载配置**：按 `gpu` / `npu` 构建场景加载 `config/layers` 层配置、`config/manifests` 清单配置和 `config/artifacts` 产物配置分片
3. **验证配置**：验证配置文件的正确性
4. **准备构建目标**：根据用户指定的参数准备构建目标
5. **下载依赖**：按每层 `config/artifacts/<layer>/download.json` 和 `build.json` 准备本地依赖包
6. **构建镜像**：根据依赖顺序构建镜像
7. **推送镜像**：推送构建完成的镜像到仓库
8. **生成文档**：生成镜像信息文档

### 4.2 构建模式

#### 4.2.1 串行构建

串行构建按照依赖顺序依次构建每个镜像，适用于资源有限的环境。

#### 4.2.2 并行构建

并行构建同时构建多个不相互依赖的镜像，提高构建效率。

#### 4.2.3 多设备构建

多设备构建同时构建不同设备类型的镜像，适用于需要同时支持多种设备的场景。

### 4.3 分布式多架构构建机制

当前工程通过 Docker Buildx / BuildKit 支持 x86_64 和 arm64 双架构构建。工程侧使用 Docker 的架构名 `amd64` / `arm64`，并在工具层集中映射到外部产物命名需要的 `x86_64` / `aarch64`。

默认命令：

```bash
python -m build_system.cli.build npu
```

会生成多架构构建：

```bash
docker buildx build --platform linux/amd64,linux/arm64 --push ...
```

如果传入单架构：

```bash
python -m build_system.cli.build --arch amd64 npu
python -m build_system.cli.build --arch arm64 npu
```

则生成单平台 `--load` 构建，适合本地调试。

在多节点 builder 中，BuildKit 会把 `linux/amd64` 子构建调度到 amd64 能力节点，把 `linux/arm64` 子构建调度到 arm64 能力节点。Dockerfile 里的 `RUN` 在对应节点本地执行；镜像层、缓存元数据和多架构 manifest 通过 registry 汇合。

### 4.4 COPY 与 build context 数据流

Dockerfile 的 `COPY` 只读取构建上下文中的文件。这个仓库把项目根目录作为 build context，因此 `cache/` 下的本地准备产物必须先在发起构建的机器上存在。

典型流程：

1. `prepare` 步骤把依赖准备到 `cache/`，例如 `cache/cann_common/9.0.0/amd64/`、`cache/torch_npu/2.11.0rc3/amd64/`、`cache/torch_npu/2.11.0rc3/arm64/`。
2. 发起端执行 `docker buildx build`，BuildKit 接收 Dockerfile 和 build context 内容。
3. amd64 子构建执行 `COPY cache/torch_npu/${TORCH_NPU_VERSION}/${TARGETARCH}/...` 时，`TARGETARCH=amd64`，消费 `cache/torch_npu/2.11.0rc3/amd64/`。
4. arm64 子构建执行同一条 `COPY` 时，`TARGETARCH=arm64`，消费 `cache/torch_npu/2.11.0rc3/arm64/`。
5. 源码 wheel 和下载产物按 artifact 元数据决定是否增加设备目录，例如 `cache/vllm_ascend/${VLLM_ASCEND_VERSION}/${TARGETARCH}/${DEVICE}/...`。

这意味着远端 ARM 构建节点本地磁盘上有某个文件并不足够；除非它也进入发起端 build context 或由 BuildKit 缓存/输出机制准备，否则 Dockerfile 的 `COPY` 看不到它。

离线缓存命名遵循以下规则：

- 普通缓存目录统一为 `cache/<artifact_name>/<version>/<arch>/`。
- 设备相关缓存目录统一为 `cache/<artifact_name>/<version>/<arch>/<device>/`。
- 架构目录使用 Docker `TARGETARCH`：`amd64`、`arm64`。
- wheel、`.run`、二进制和解压型工具都放在该目录下，保留原始文件名或 Dockerfile 消费的稳定子目录。

当前 artifact 到缓存路径的完整表见 `docs/ARTIFACT_SCHEMA.md`。

### 4.5 A2/A3/A5 设备展开

设备元数据来自 `config/manifests/devices.json`：

| 设备 | 描述 | CANN ops 包 | SOC 版本 | 发布后缀 |
|------|------|-------------|----------|----------|
| a2 | Ascend A2 / 910B | `Ascend-cann-910b-ops` | `ascend910b1` | `a2` |
| a3 | Ascend A3 | `Ascend-cann-A3-ops` | `ascend910_9391` | `a3` |
| a5 | Ascend A5 / 950 | `Ascend-cann-950-ops` | `ascend950` | `a5` |

NPU 链路是 `1,2,3,5,6,7,8,9,10`。其中 `1,2,3,5,6,7,8` 是跨 A2/A3/A5 共享层；从 `9-ascend-device` 开始按设备分叉，后续 NPU 层继承对应设备基础镜像。

- `5-cann-torch` 从离线缓存 `cache/cann_common/${CANN_VERSION}/${TARGETARCH}/` 安装共享 CANN toolkit/NNAL，并安装 CPU PyTorch、`torch_npu` 和通用 NPU Python 依赖。
- `9-ascend-device` 从 `cache/cann_device_ops/${CANN_VERSION}/${TARGETARCH}/${DEVICE}/${CANN_OPS_PACKAGE}_*.run` 安装设备 CANN ops，并通过较粗粒度 split copy 控制新增层大小。
- `7-python-npu` 安装 NPU 强依赖包（MindSpeed/MindIE + 推理引擎 vLLM/SGLang）。
- `9-ascend-device` 安装设备 CANN ops 基线和 SOC 相关修复。和 SOC 相关修复。
- `10-ascend-latest` 只安装轻量 release patch，刷新最终镜像元数据和冒烟验证入口，并发布最终镜像。

最终发布镜像格式：

```text
swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:{tag}
swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:{tag}
swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a5-ubuntu:{tag}
```

当前 `config/layers/layers-npu.json` 的 release tags 只包含 `${GLOBAL_TAG}`，默认值由 `config/global-config.json` 的 `GLOBAL_TAG` 统一定义（最新已发布版本见 [supported-image.md](../supported-image.md)）。普通构建不默认发布 `latest` 标签；需要在确认版本镜像完整后执行 `./build.sh release`，将 a2/a3/a5 的 `latest` 元数据指向当前版本。

```bash
./build.sh release --dry-run
./build.sh release
```

`release` 目标只移动 registry manifest 元数据，不构建 Dockerfile。它会先检查当前版本源镜像是否包含期望平台，发布后再校验 `latest`。

### 4.6 构建缓存

构建过程中默认会使用 registry-backed Docker Buildx 缓存来提高 release 全量构建速度，并在构建前跳过已经完整发布的目标镜像：

```bash
--cache-from=type=registry,ref=<registry>/build-cache:<tag>
--cache-to=type=registry,ref=<registry>/build-cache:<tag>,mode=max
```

- 设置 `ENABLE_REGISTRY_BUILD_CACHE=0` 可关闭 registry cache 参数。
- 设置 `DISABLE_DOCKER_BUILD_CACHE=1` 会同时禁用 BuildKit cache 并添加 `--no-cache`。
- 使用 `--force` 可绕过已存在镜像跳过逻辑。

## 5. 构建结果

### 5.1 镜像生成

构建完成后，会生成以下镜像：

- **基础镜像**：Ubuntu 基础镜像
- **环境镜像**：Python 环境镜像
- **核心镜像**：Ascend Torch 环境镜像
- **框架镜像**：Ascend Mind 和 Ascend Infer 环境镜像
- **应用镜像**：Ascend Agent 环境镜像

### 5.2 镜像命名

镜像命名规则如下：

- **发布镜像**：`swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-{device}-ubuntu:{tag}`
- **开发镜像**：`swr.cn-north-4.myhuaweicloud.com/ascend-sact/{software}-{version}:{tag}`

### 5.3 构建日志

构建日志会保存在 `logs` 目录中，按构建目标和设备类型分类：

- `logs/{target}.log`：通用构建日志
- `logs/{target}-{device}.log`：设备特定的构建日志

### 5.4 构建文档

构建完成后，会生成 `cache/ascend_install.md` 文件，记录镜像信息及软件清单。

## 6. 常见问题

### 6.1 构建失败

- **依赖下载失败**：检查网络连接，确保能够访问依赖包源
- **Docker 权限问题**：确保当前用户有权限运行 Docker 命令
- **资源不足**：确保系统有足够的内存和磁盘空间

### 6.2 镜像推送失败

- **认证失败**：确保已登录华为云 SWR 仓库
- **网络问题**：检查网络连接，确保能够访问 SWR 仓库
- **权限不足**：确保有推送镜像的权限

### 6.3 多架构构建失败

- **binfmt_misc 配置失败**：重新运行 `docker run --rm --privileged tonistiigi/binfmt --install all`
- **Buildx 配置问题**：检查 Buildx Builder 实例配置
- **依赖包不支持**：确保依赖包支持目标架构

## 7. 优化建议

### 7.1 提高构建速度

- **使用并行构建**：启用 `--parallel` 参数
- **调整工作线程**：默认 `-w 2` 适合双架构常规构建；`--device all` 发布构建建议使用 `-w 4`
- **使用缓存**：确保 Docker Buildx 缓存正常工作

### 7.2 减小镜像大小

- **多阶段构建**：使用多阶段构建减小镜像大小
- **清理临时文件**：在 Dockerfile 中清理临时文件
- **合理组织层**：合理组织 Dockerfile 指令，减少镜像层

### 7.3 提高镜像质量

- **使用非 root 用户**：在容器中使用非 root 用户
- **设置健康检查**：为容器设置合理的健康检查
- **配置环境变量**：合理配置环境变量

## 8. 自动化构建

### 8.1 CI/CD 集成

可以使用 GitHub Actions 或 GitCode CI 实现自动化构建：

1. **配置 CI/CD 流程**：创建 CI/CD 配置文件
2. **设置构建触发器**：设置代码提交或定时触发
3. **配置构建参数**：在 CI/CD 配置中设置构建参数
4. **推送镜像**：构建完成后自动推送镜像到仓库

### 8.2 定时构建

可以设置定时构建来保持镜像的更新：

- **每日构建**：每日构建最新版本的镜像
- **版本构建**：当软件版本更新时构建新镜像
- **手动触发**：提供手动触发构建的方式

## 9. 构建最佳实践

1. **使用最新的 Docker 版本**：确保使用最新的 Docker 和 Docker Buildx 版本
2. **合理配置构建参数**：根据实际情况配置构建参数
3. **监控构建过程**：查看构建日志，及时发现问题
4. **验证构建结果**：构建完成后验证目标镜像是否正常运行
5. **文档化构建过程**：记录构建过程和结果

## 10. 故障排查

### 10.1 查看构建日志

```bash
# 查看构建日志
cat logs/{target}.log

# 查看设备特定的构建日志
cat logs/{target}-{device}.log
```

### 10.2 检查 Docker 状态

```bash
# 检查 Docker 状态
sudo systemctl status docker

# 检查 Docker Buildx 状态
docker buildx inspect
```

### 10.3 验证目标镜像

```bash
# 运行镜像
docker run -it --rm {image_name} bash

# 验证环境
python -c "import torch; import torch_npu; print('Environment check passed')"
```
