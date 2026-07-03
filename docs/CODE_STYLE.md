# 代码风格指南

本仓库的代码风格优先服务于可复现构建、跨架构复用和小范围可回滚变更。没有统一格式化工具配置时，以现有文件风格和下列约束为准。

## Python

- 使用 `snake_case` 命名函数、变量和模块，使用 `CamelCase` 命名类，常量使用全大写下划线。
- 优先使用标准库和仓库内已有 helper，不为简单逻辑新增依赖。
- 配置解析、架构映射、设备映射等公共逻辑应放在 `build_system/` 对应模块中，避免在脚本和 Dockerfile 中复制分支判断。
- 新增构建行为时优先补充或更新 `test/` 下的直接 `unittest` 风格测试。不要为了测试引入 pytest 依赖。
- 复杂逻辑只添加必要注释，说明原因和边界；避免重复代码本身已经表达的动作。

## Dockerfile

- NPU Dockerfile 不通过 apt 安装 CANN。CANN toolkit/NNAL 从 `cache/cann_common/...` 安装，设备 ops 从 `cache/cann_device_ops/...` 安装。
- NPU 镜像中的 PyTorch 使用 CPU wheel，CUDA PyTorch 只属于 `4-cuda-torch` 分支。
- 复杂、慢速或网络敏感的软件准备应优先进入 artifact cache 阶段，由 Dockerfile 从 `cache/` 消费。
- Dockerfile 路径使用 Docker `TARGETARCH`：`amd64`、`arm64`。上游 URL 需要的 `x86_64`、`aarch64` 等映射应集中在 `build_system/artifacts/manager.py` 或配置中。
- 大目录复制应按层归属和体积控制拆分。共享内容放在设备分叉前，设备差异只放在 `device_variant` 层。
- `uv pip install`、`npm install` 等会产生缓存的 RUN 块应在同一层清理缓存，避免后续层删除但镜像体积仍保留。

## Shell

- 构建脚本使用 `set -euo pipefail` 或至少 `set -e`，在需要命令展开和数组时显式使用 bash。
- 文件路径和变量展开使用双引号，下载或安装脚本要对目标文件做非空校验。
- 架构、设备、版本等输入应来自环境变量或 artifact 元数据，避免硬编码单设备逻辑。
- 容器内可复用脚本放在 `config/scripts/`，宿主机构建和缓存业务代码放在 `build_system/` 或对应 artifact 脚本目录。

## JSON 配置

- 现有配置文件使用 4 空格缩进，字符串使用双引号，键名使用小写下划线。
- 层级归属由 `config/layers/*.json` 表达，artifact 归属由 `config/artifacts/<layer>/download.json` 和 `build.json` 表达。
- `cache_reuse` 只使用明确语义：`project_bound`、`arch_bound`、`device_bound`。不要把共享重型产物误标为 `device_bound`。
- 版本默认值尽量集中在 artifact 元数据或 `global-config.json`，Dockerfile build args 消费这些变量。

## 文档

- 文档中的镜像链路、发布标签、artifact 路径和默认版本必须能从当前配置或 Dockerfile 追溯。
- 历史分析类文档应明确标注状态，避免把旧问题描述成当前事实。
- 更新发布行为、层级归属或缓存路径时，同步检查 `README.md`、`supported-image.md`、`docs/ARCHITECTURE.md`、`docs/BUILD_GUIDE.md`、`docs/ARTIFACT_SCHEMA.md`、`docs/USAGE_GUIDE.md` 和 `test/README.md`。

## 验证

常用轻量验证命令：

```bash
python test/test_config_consistency.py
python test/test_container_smoke.py
python test/test_build_logic.py
python -m py_compile build_system/cli/build.py build_system/artifacts/manager.py build_system/planning/image.py build_system/execution/runner.py
```

Dockerfile 或构建系统行为变化时，再按影响范围运行：

```bash
python test/test_multi_device.py
python test/test_dependency_manager.py
python test/test_refactored_build.py
python -m build_system.cli.build --dry-run --device all --arch amd64 npu
```
