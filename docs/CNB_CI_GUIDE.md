# 腾讯云 CNB (`cnb.cool`) 免费双架构 CI 接入指南

本指南说明如何借助 **腾讯云 CNB（`cnb.cool`）** 的免费原生 `amd64` + `arm64/v8` 算力，以 **“无组网 Split-Build + Manifest 合并”** 模式构建 `ascend-docker` 双架构镜像，彻底摆脱本机与远程 ARM 节点之间的 SSH 组网和代理排障。

## 1. 为什么选择无组网 Split-Build 模式

| 维度 | 旧模式（`multi-arch-builder`） | 新模式（单架构原生 CI + Manifest 合并） |
| :--- | :--- | :--- |
| 跨机网络 | 需打通 `amd64 -> ssh://arm64` 隧道 | **零组网**：amd64 与 arm64 各自独立推送 SWR |
| 触发方式 | 强依赖 `ARM64_NODE_SSH` | `./build.sh --arch <amd64\|arm64> --push --arch-tag-suffix` 自动识别本机原生架构 |
| 产物命名 | 直接推送 `:<tag>` | 分别推送 `:<tag>-amd64` / `:<tag>-arm64`，最后 5 秒合并为 `:<tag>` |

## 2. 申请与开通 CNB 账号（约 3 分钟）

1. 访问 [https://cnb.cool](https://cnb.cool)，使用微信扫码登录即可自动开通免费额度（云原生构建 **160 核时/月** + 云原生开发 **1600 核时/月** + 100 GiB 对象存储）。
2. 创建组织（如 `ascend-sact`）并导入/同步 `ascend-docker` 仓库（支持从 GitCode / GitHub 镜像同步或添加第二个 git remote 推送）。
3. **创建私有密钥仓库**（如 `https://cnb.cool/<your-org>/ci-secrets`），在其中新建 `swr-secrets.yml`：
   ```yaml
   SWR_REGISTRY: swr.cn-north-4.myhuaweicloud.com
   SWR_USERNAME: <你的华为云 SWR 登录用户名>
   SWR_PASSWORD: <你的华为云 SWR 长期登录指令>
   ```
4. 取消 `.cnb.yml` 中 `imports:` 两行的注释，指向上述私有密钥文件即可（CNB 仅在构建运行时安全注入，不会明文回显）。

## 3. 触发构建与合并多架构 Manifest

1. **快速门禁**：每次 `push` / `pull_request` 自动在 4C `cnb:arch:amd64` 节点运行 `./scripts/agent_check.sh --json`（耗时约 2 秒）。
2. **双架构并行构建**：在 CNB 页面点击触发 `web_trigger_build_npu`（可覆盖 `TARGET_DEVICE` 如 `a2`/`a3`/`a5`，及 `TARGET_LAYERS` 如 `9` 或 `npu`）：
   - `amd64` 节点自动推送 `...:<tag>-amd64`
   - `arm64:v8` 节点自动推送 `...:<tag>-arm64`
3. **合并最终多架构镜像**：两条流水线完成后，点击触发 `web_trigger_merge_manifest`，调用 `scripts/publish_multiarch_manifest.sh` 在 SWR 服务端零流量合成 `ascend-<device>-ubuntu:<tag>`。

## 4. 省核时建议（大版本全量 9 层构建）

- 日常仅改 Layer 8/9 时，走 `web_trigger_build_npu`（8C 节点约 5–10 分钟，仅耗 ~1 核时）。
- 升级 CANN / Python 需全量重建 9 层时，在 CNB 仓库页点击 **云原生开发（VS Code）**（走独立的 **1600 核时/月** 免费额度，16C + Docker），直接在开发机内执行单架构原生构建并推送至 SWR 缓存。
