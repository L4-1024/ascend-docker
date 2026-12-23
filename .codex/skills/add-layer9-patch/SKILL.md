---
name: add-layer9-patch
description: 向 Layer 9（9-ascend-release）增量添加热修 wheel、依赖覆盖或 CANN 自定义算子包，自动计算 SHA-256 并配置构建期 CPU 门禁校验。无需重建 Layer 5-8 重型层。
---

# 添加 Layer 9 声明式补丁（Add Layer 9 Patch）

## 执行步骤

1. **准备资产**：将目标 `.whl` 或算子源码包放入 `cache/layer9_assets/`（或通过 `scripts/prepare_layer9.sh` 自动拉取/生成）。
2. **计算 SHA-256**：
   ```bash
   sha256sum cache/layer9_assets/<relative_file>
   ```
3. **登记到 `config/layers/9-ascend-release/manifest.json`**：
   - 无依赖覆盖包加入 `local_wheels_nodeps`
   - 需解析轻量依赖的包加入 `local_wheels_with_deps`（自动尊重 `npu-exclude.txt`）
   - 自定义算子加入 `custom_ops`，并精确声明 `devices`（如 `["a2"]`）与 `arches`（`["amd64", "arm64"]`）
   - 在 `verify` 节补充对应的 `imports` / `metadata_only` / `cli_checks` 断言
4. **本地静态与 Schema 校验**：
   ```bash
   ./scripts/agent_check.sh
   ```
5. **仅重建 Layer 9**：
   ```bash
   ./build.sh --device a2 --force 9
   ```
