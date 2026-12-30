# 多路径双架构构建指南（华为云 Builder × CNB）

`ascend-docker` 同时支持 **华为云双架构 ECS Builder** 与 **CNB（`cnb.cool`）** 两条独立构建路径，并支持 **单机单边补齐 / 跨路径自动合流**。所有路径共享同一套 Dockerfile、层级配置与 SWR 镜像命名规范，可按场景随时切换或混合使用。

<p align="center">
  <img src="../assets/images/03-multipath-ci-topology.jpg" alt="华为云 Builder × CNB 多路径双架构构建与自动合流" width="95%"/>
</p>

## 1. 三条构建路径对比

| 构建路径 | 触发入口 | 底层算力 | 产物形态 | 适用场景 |
| :--- | :--- | :--- | :--- | :--- |
| **路径 A：华为云双架构 Builder（主力）** | `ecs-builder` 上执行 `./build.sh --device a2 npu`（不传 `--arch`） | `ecs-builder` (x86_64) + `ecs-7db7` (ARM64)，`multi-arch-builder` | 一次构建直出双架构统一 manifest 推至 SWR | 正式大版本全量发布（A2/A3/A5）、重编译、复用本机全量缓存 |
| **路径 B：CNB 双架构独立并行（云原生并行）** | 手动按钮或 OpenAPI 分别触发 `api_trigger_build_amd64` + `api_trigger_build_arm64` | CNB 16C x86_64 + 16C ARM64（走 `vscode` 服务复用 1600 核时/月额度） | 先推 `:<tag>-amd64` / `:<tag>-arm64`，`AUTO_MERGE_MANIFEST=1` 每层自动合并为统一 manifest | 不开按需 ECS 的日常迭代、单层验证、团队按需触发 |
| **路径 C：单机单边补齐 / 跨路径混跑** | 任意单台主机运行 `AUTO_MERGE_MANIFEST=1 ./build.sh --arch <amd64\|arm64> --push --arch-tag-suffix --device a2 npu` | 单台原生宿主机（`native-single-arch-builder`，免 `ARM64_NODE_SSH`） | 推单边 tag 后自动探测 SWR 对端架构（无论来自 CNB 还是 ECS），齐全即自动合流 | 某条链路单边异常时快速补齐、仅开一台 ECS 调试单架构 |

## 2. CNB 账号、密钥与 1600 核时额度复用

1. **开通与同步**：在 [https://cnb.cool](https://cnb.cool) 创建组织（如 `ascend-sact`）并托管 `ascend-docker` 仓库。
2. **私有密钥仓**：在 `https://cnb.cool/<org>/ci-secrets` 中维护 `swr-secrets.yml`（通过 `.cnb.yml` 的 `imports:` 安全注入，不回显）：
   ```yaml
   SWR_REGISTRY: swr.cn-north-4.myhuaweicloud.com
   SWR_USERNAME: <你的华为云 SWR 登录用户名>
   SWR_PASSWORD: <你的华为云 SWR 长期登录指令>
   ```
3. **1600 核时/月额度复用机制**：
   - CNB 社区版「云原生构建-CPU」仅 `160 核时/月`，而「云原生开发-CPU」独立享有 `1600 核时/月`（10 倍）。
   - `.cnb.yml` 在流水线中声明 `services: [docker, {name: vscode, options: {keepAliveTimeout: 30s}}]` 并在构建完成后通过末尾 `type: vscode:go` 释放环境，自动计入 1600 核时开发额度。
   - **重要限制**：CNB 单次 build 仅允许启动 **1 条** `vscode` 流水线（第 2 条会被跳过）。因此双架构并行请**分别触发** `web_trigger_build_amd64` + `web_trigger_build_arm64`（或 OpenAPI `api_trigger_build_amd64` + `api_trigger_build_arm64`），两次独立 build 可并发执行。

## 3. 触发方式与自动合流（手动触发，默认关闭 push 自动 CI）

为节省核时，`.cnb.yml` 已关闭 `push` / `pull_request` 自动构建，全部走手动按钮（`.cnb/web_trigger.yml`）或 OpenAPI：

1. **双架构并发构建**：分别触发 `amd64` 与 `arm64` 流水线（可选覆盖 `TARGET_DEVICE` 如 `a2`/`a3`/`a5`、`TARGET_LAYERS` 如 `9` 或 `npu`、`GLOBAL_TAG`、`FORCE_REBUILD`）。
2. **逐层自动合并 Manifest**：CNB 默认启用 `AUTO_MERGE_MANIFEST=1`。每层推送完 `:<tag>-amd64` 或 `:<tag>-arm64` 后，`runner.py` 会自动检查对端架构镜像是否就绪，双端齐全即自动执行 `docker buildx imagetools create` 合成 `:<tag>`。
3. **手工兜底合并**：如需单独重合并最终发布镜像，可触发 `web_trigger_merge_manifest` / `api_trigger_merge_manifest`，或在本机直接执行：
   ```bash
   ./scripts/publish_multiarch_manifest.sh \
     --image swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu \
     --tag ${GLOBAL_TAG}
   ```

## 4. 关键兼容性与多路径共存原则

- **并发防覆盖**：不要对**同一个 `GLOBAL_TAG` 的同一个架构**在华为云 Builder 和 CNB 同时发起构建；跨架构分工（如一边跑 `amd64`、一边跑 `arm64`）或不同 `GLOBAL_TAG` 隔离验证则完全安全。
- **跨路径分层复用**：两条路径均以 SWR 上的分层镜像作为跳过判定依据，任意一边推完的底层镜像，另一边都会自动识别跳过。
- **ARM64 64KB 页构建期保护**：针对 CNB ARM64（TaiShan + 64KB 页）在构建期 `import torch` 触发 `pytorch/cpuinfo#457` SIGSEGV 的问题，已在 Forge 与 Layer 5/7/8/9 的**构建期**注入 `OMP_NUM_THREADS`，未写入最终 runtime 镜像 `ENV`，不影响业务容器运行。
