---
name: bump-version-release
description: 升级 ascend-docker 的全局发布版本（GLOBAL_TAG），同步 manifest、支持镜像文档、selector 矩阵并执行发布前检查。当准备发新版本（如 v4.9.5）或刷新发布元数据文档时使用。
---

# 升级全局发布版本（Bump Version & Release Docs）

## 执行步骤

1. **更新版本号单一真源**：
   - `config/global-config.json` -> `image_coordinates.global_tag.version`
   - `config/layers/9-ascend-release/manifest.json` -> `version`
2. **同步发布文档与选择器**：
   - 使用 `python3 scripts/gen_release_notes.py` 生成或更新 `docs/releases/<tag>.md`
   - 更新 `README.md`、`supported-image.md` 与 `docs/selector/index.html` 中的版本矩阵
3. **运行一键校验**：
   ```bash
   ./scripts/agent_check.sh
   ```
4. **验证多架构镜像（发版前必做）**：
   ```bash
   docker buildx imagetools inspect <registry>/ascend-a2-ubuntu:<tag>
   ```
   确认输出同时包含 `linux/amd64` 与 `linux/arm64`。
