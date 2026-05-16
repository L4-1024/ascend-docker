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
git clone https://github.com/ascend/ascend-docker.git
cd ascend-docker
```

### 2.2 配置构建参数

构建参数可以通过以下方式配置：

1. **环境变量**：设置环境变量来覆盖默认配置
2. **命令行参数**：通过构建脚本的命令行参数指定
3. **配置文件**：修改 `config/config.common.json`、`config/config.gpu.json`、`config/config.npu.json`、`config/devices.json` 和 `config/software.json`

### 2.3 下载依赖

构建脚本会自动下载所需的依赖包，包括：

- CANN 包
- torch_npu 包
- mindstudio_jupyter 包
- 其他 Python 依赖

## 3. 构建命令

### 3.1 构建脚本使用方法

```bash
usage: build.py [-a {amd64,arm64}] [-d {a2,a3,a5,all}] [-p] [--no-parallel] [-w WORKERS] [--dry-run] [--force] [-h] [{1,2,3,4,5,6,7,8,9,10,npu} ...]

Docker 镜像批量构建脚本

positional arguments:
  {1,2,3,4,5,6,7,8,9,10,npu}  指定要构建的版本，可一次指定多个，留空则默认构建从配置入口推导的 npu 序列：1,2,4,5,6,7,8,9,10

options:
  -a, --arch {amd64,arm64}  指定构建的目标架构，若不指定则使用默认多架构配置,并且推送SWR仓库; 开发环境选择amd64或者arm64
  -d, --device {a2,a3,a5,all}  指定设备类型，默认为 all（同时构建 a2、a3 和 a5），特殊情况可指定单个设备类型
  -p, --parallel            启用并行构建模式（默认启用），使用 --no-parallel 禁用
  --no-parallel             禁用并行构建模式，使用串行构建
  -w, --workers WORKERS     并行构建的最大工作线程数，默认为1
  --dry-run                 只输出构建计划和本地依赖准备项，不下载依赖且不执行 docker build
  --force                   即使目标镜像已存在也强制重新构建
  -h, --help                显示帮助信息并退出
```

### 3.2 构建示例

#### 3.2.1 本地构建 amd64 架构的单个镜像层

```bash
python scripts/build.py --arch amd64 4
```

#### 3.2.2 构建双架构（x86/arm64）镜像并推送

```bash
python scripts/build.py npu
```

#### 3.2.3 构建特定设备类型的镜像

```bash
# 构建 a2 设备的镜像
python scripts/build.py --device a2 npu

# 构建 a3 设备的镜像
python scripts/build.py --device a3 npu

# 构建 a5 设备的镜像
python scripts/build.py --device a5 npu
```

#### 3.2.4 构建指定版本的镜像

```bash
# 构建 NPU 序列所有镜像层
python scripts/build.py npu

# 构建特定版本的镜像
python scripts/build.py 4 5 6

# 只查看构建计划、镜像名、Dockerfile、prepare步骤和buildx命令
python scripts/build.py --dry-run --device a2 --arch amd64 npu
```

## 4. 构建流程详解

### 4.1 构建步骤

1. **解析命令行参数**：解析用户指定的构建参数
2. **加载配置**：加载 `config/config.json` 入口清单、拆分后的层配置、`devices.json` 和 `software.json`
3. **验证配置**：验证配置文件的正确性
4. **准备构建目标**：根据用户指定的参数准备构建目标
5. **下载依赖**：按拆分层配置中的 `prepare` 字段准备本地依赖包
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

### 4.3 构建缓存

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

构建完成后，会生成 `tmp/ascend_install.md` 文件，记录镜像信息及软件清单。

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
- **增加工作线程**：通过 `-w` 参数增加并行工作线程数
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
