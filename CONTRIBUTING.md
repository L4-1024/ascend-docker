# 参与贡献（Contributing Guide）

感谢你关注 **灵镜 (`ascend-docker`)**！无论是提交新版本组件适配、补充自定义算子、优化分层构建体积，还是反馈实机兼容问题，都非常欢迎。

## 1. 仓库定位与红线

- **纯净公共底座**：本仓库仅维护通用基础镜像构建框架、公共依赖清单与验证工具。
- **严禁提交敏感或私有信息**：禁止提交任何私有业务代码、内网挂载路径、私有镜像仓域名、Workspace/作业 ID、工号、Token/私钥，以及大体积二进制包（`*.whl`、`*.run`、`*.tar.gz`、`stage/`、`cache/`、`.omx/`）。

## 2. 开发与提交流程

1. Fork 仓库并基于 `main` 创建特性分支（例如 `feat/cann-9.3-adapt` 或 `fix/layer9-scipy`）。
2. 如需调整 Layer 9 发布层依赖或自定义算子：
   - 修改 `config/layers/9-ascend-release/manifest.json`（声明精确版本与 `sha256`）。
   - 使用 `scripts/prepare_layer9.sh --assets-dir <local_assets_dir>` 校验并生成干净的 `stage/` 目录。
   - 若升级了 `GLOBAL_TAG`，同步更新 `config/global-config.json`、`README.md` 与 `supported-image.md`。
3. **提交前必跑门禁**（推荐挂为本地 `pre-commit` 钩子）：
   ```bash
   # 手动执行全量检查
   bash scripts/pre_release_check.sh

   # 可选：安装为 git pre-commit 钩子
   ln -sf ../../scripts/pre_release_check.sh .git/hooks/pre-commit
   ```
4. **镜像质量双门禁**：
   - 构建期（无 NPU 宿主机安全模式）：`verify-ascend-image --mode build-cpu`
   - 集群实机冒烟（有 NPU 设备环境）：`verify-ascend-image --mode runtime-npu`

## 3. 基于灵镜扩展自定义镜像

如果你希望在不修改上游主线的前提下，为自己的模型或团队叠加专属算子/依赖，请直接参考 [examples/custom-layer-template](examples/custom-layer-template/README.md)。

## 4. 双仓同步（GitCode ↔ GitHub）

维护者可使用 `scripts/sync_github_mirror.sh` 在通过 `pre_release_check.sh` 门禁后，将主线与 Release Tag 同步至 GitHub 镜像仓。
