---
name: build-a2-npu-dual-arch
description: 端到端构建指定设备（a2/a3/a5）双架构（linux/amd64 + linux/arm64）NPU 镜像链并推送至远端仓库。当需要完整构建 NPU 镜像、验证双架构支持、或执行生产级 NPU 镜像发布时使用此 skill。覆盖全链路构建、推送和验证。不绑定具体版本号，所有版本从 config/ 动态读取。
---

# NPU 双架构镜像端到端构建

构建指定设备的 linux/amd64 + linux/arm64 双架构 NPU 镜像链并推送至 SWR。

## 版本来源

所有版本号从配置文件动态读取，skill 不硬编码任何版本：

```bash
# 全局镜像 tag
jq -r '.image_coordinates.global_tag.version' config/global-config.json

# 各层软件版本
jq -r '.[].version' config/layers/*/software.json
```

构建命令会自动从 `software.json` 和 `download/meta.json` 解析版本，无需手动指定。

## 执行流程

### 1. 环境预检

```bash
# 确认 builder 状态（需要双节点：本机 amd64 + 远程 arm64）
docker buildx ls | grep multi-arch-builder

# 确认远程 ARM 节点可达
ssh arm 'hostname && docker info | grep -i Proxy'

# 切换到正确的 builder
docker buildx use multi-arch-builder
```

如果 builder 不存在或节点异常，执行 `./build.sh --setup-builder` 重建。

### 2. 预览构建计划

```bash
# 查看会产出哪些镜像（不执行构建）
./build.sh -d <device> --list-images npu

# 标注已存在状态
./build.sh -d <device> --list-images --exists npu
```

确认镜像清单和 tag 与预期一致后再执行。

### 3. 执行构建

```bash
./build.sh -d <device> npu
```

**关键参数：**
- `-d <device>`: 指定设备（a2/a3/a5）
- `npu`: 构建 NPU 镜像链（排除 Layer 4 GPU 分支）
- **不要传 `--arch` 参数**：双架构构建依赖 buildx 多平台能力，传 `--arch` 会变成单架构

**三阶段自动执行：**
1. **Phase 1 - Cache 准备**：下载/构建所有 artifact（CANN runfiles、源码构建 torch_npu/torchvision_npu 等）
2. **Phase 2 - Staging**：硬链接组装到 `stage/` 目录
3. **Phase 3 - Docker 构建**：buildx 多架构构建 + 推送至 SWR

### 4. 关键注意事项

**源码构建 artifact 耗时较长：**
- `torch_npu`、`torchvision_npu` 等方法为 `build` 的 artifact 需要源码构建
- 每个架构耗时 20-40 分钟，双架构总计翻倍
- 这些 artifact 的构建脚本在 `config/layers/*/build/` 下

**缓存配置：**
- 保持 `DISABLE_DOCKER_BUILD_CACHE=0`（默认值）
- 不要混淆 pip `--no-cache-dir` 与 Docker/BuildKit `--no-cache`
- `ENABLE_REGISTRY_BUILD_CACHE=1` 启用 registry 层缓存

**推送失败处理：**
如果 push 报 `proxyconnect connection refused`：
1. 检查远程 ARM 节点的 Docker daemon 代理配置：`ssh arm 'cat /etc/docker/daemon.json'`
2. 用 scratch probe 验证推送能力
3. 修复后 `ssh arm 'systemctl restart docker'`

### 5. 进度监控

```bash
# Cache 准备日志
tail -f logs/cache/run.log

# Staging 日志
tail -f logs/stage/run.log

# Docker 构建日志（每层一个）
ls logs/build/
```

### 6. 完成验证

从构建计划中提取镜像清单后，逐一验证双架构：

```bash
# 动态获取当前 tag
TAG=$(jq -r '.image_coordinates.global_tag.version' config/global-config.json | sed 's/\${GLOBAL_TAG:-//;s/}//')
REGISTRY="swr.cn-north-4.myhuaweicloud.com/ascend-sact"

# 验证每层镜像均包含双架构
./build.sh -d <device> --list-images npu | tail -n +3 | while read idx scope arch image; do
    echo "=== $image ==="
    docker buildx imagetools inspect "$image" | grep -E 'linux/(amd64|arm64)'
done
```

**成功标准：** 每条输出同时包含 `linux/amd64` 和 `linux/arm64`。

### 7. 错误恢复

```bash
# 跳过已完成的 cache 准备（中断恢复）
./build.sh -d <device> --skip-cache npu

# 跳过 cache 和 staging（stage 已就绪）
./build.sh -d <device> --skip-cache --skip-stage npu

# 强制重新构建所有镜像
./build.sh -d <device> --force npu

# 只构建某一层
./build.sh -d <device> <layer_index>
```

## 经验教训

- 多节点 buildx 中远程 ARM 节点有独立的 Docker daemon、认证、代理和 BuildKit 状态，shell 通不代表 Docker 通
- `buildx imagetools inspect` 是验证推送成功的唯一可靠手段，无活跃进程不等于成功
- 缺少 `.rc` 文件的构建日志通常是中断产物，只能作为部分证据
- 从第一个缺失层恢复，不要全链重建；runner 会跳过已包含预期平台的镜像
