---
name: debug-build-failure
description: 快速定位 ascend-docker 在 cache、stage 或 docker buildx 阶段的构建失败，并最小化重跑单层恢复。
---

# 构建失败定位与单层恢复（Debug Build Failure）

## 执行步骤

1. **先读结构化报告（0 噪声定位）**：
   ```bash
   cat logs/build-report-latest.json
   ```
   锁定 `status == "failed"` 的 `layer`、`device`、`arch` 与 `log_file`。
2. **按三阶段区分根因**：
   - **Cache 阶段失败**：查看 `logs/cache/layer-<N>.log`；常见原因为镜像源超时、wheel 校验失败或源码构建容器缺依赖。
   - **Stage 阶段失败**：查看 `logs/stage/layer-<N>.log`；常见原因为 `cache/layer9_assets` 缺失或 SHA-256 不匹配（fail-fast）。
   - **Buildx 阶段失败**：查看 `log_file` 末尾 80 行；若出现 `proxyconnect` / `connection refused`，参考 `docs/troubleshooting/build-recovery-notes.md` 检查本机与 `ssh arm` 节点的 Docker 代理。
3. **验证修复后仅重跑失败单层**：
   ```bash
   ./scripts/agent_check.sh
   ./build.sh --device <a2|a3|a5> --force <N>
   ```
4. **收口核验**：确认 `docker buildx imagetools inspect <image>` 包含预期平台后再推进下游层。
