## 约定

> **在线交互式选型**：按芯片（A2/A3/A5）、架构（`amd64`/`arm64`）与模式一键生成拉取及 30 秒实机自检命令 → 1 分钟镜像选型器：https://l4-1024.github.io/ascend-docker/selector/


1. 当前工程发布的最终镜像坐标为 `swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-{device}-ubuntu:{tag}`，其中 `device` 支持 `a2`、`a3`、`a5`。
2. 当前配置的默认发布标签是 `v4.9.4`，来源于 `config/global-config.json` 的 `GLOBAL_TAG`。`config/layers/layers-npu.json` 当前只配置发布版本标签；`latest` 需要通过 `./build.sh release` 显式发布。
3. 软件构建详细信息参考镜像内文件 `/opt/ascend_install.md`。
4. `ascend-torch`、`ascend-mind`、`ascend-infer` 环境软件清单参考镜像内 `/opt/requirements/ascend-*.txt`。
5. 当前 `v4.9.4` 版本已全量构建并发布 **A2 / A3 / A5** 三种设备的 `amd64`/`arm64` 双架构统一 Index 镜像；如需历史版本定制或新芯片适配，请[提交 Issue](https://gitcode.com/Ascend-SACT/ascend-docker/issues)。

## 镜像获取

```bash
tag=v4.9.4

docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:${tag}
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:${tag}
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a5-ubuntu:${tag}
```

## 镜像验证报告参考

[model-covered-test](https://gitcode.com/Ascend-SACT/ascend-test/blob/main/reports/total-report.md)

## 镜像版本信息

| 镜像版本 | 架构支持 | 设备覆盖 | 操作系统 | 关键软件环境 | 发布日期 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| v4.9.4 | amd64/arm64 | A2/A3/A5 | ubuntu:24.04 | Python:3.13、CANN:9.2.5、torch:2.13.0+cpu、torch-npu:v2.13.0-26.3.0、torchvision:0.28.0+cpu、numpy:2.4.6、triton-ascend:3.6.0.post3、sglang:v1.0.1、sglang-omni:0.3.0、vllm:v0.35.0、vllm-ascend:v0.35.0rc、vllm-omni:v0.35.0rc1、mooncake:v0.3.14、diffusers:0.43.0、device-adapter:0.2.1（A2 含 na3d_varlen_npu、ear_vae_fused_npu） | 2026-12-21 | 当前构建配置默认发布版本（A2/A3/A5 全量双架构统一 Index） |
| v4.3 | amd64/arm64 | 已废弃 | ubuntu:24.04 | Python:3.13、CANN:9.1.0、torch:2.13.0、torch-npu:2.13.0rc1、triton-ascend:3.2.2、sglang:0.5.16、vllm:0.24.0、vllm-ascend:0.24.0rc1、mooncake:0.3.12.post1、vllm-omni:0.26.0 | 已废弃 | 已废弃，未发布（请直接使用 v4.9.4） |
| v4.2 | amd64/arm64 | A2 | ubuntu:24.04 | Python:3.13、CANN:9.0.0、torch:2.11.0、torch-npu:2.11.0rc3、triton-ascend:3.2.1、sglang:0.5.14、vllm:0.22.1、vllm-ascend:v0.22.1rc1、mooncake:0.3.8.post1、vllm-omni:v0.20.0 | 2026-07 | 历史版本 |
| v4.1 | amd64/arm64 | A2 | ubuntu:24.04 | Python:3.13、CANN:9.0.0、torch:2.11.0、torch-npu:2.11.0rc3、triton-ascend:3.2.1、sglang:0.5.13、vllm:0.20.2、vllm-ascend:v0.20.2rc1、mooncake:0.3.8.post1、vllm-omni:v0.20.0 | 2026-06 | 历史版本 |
| v4.0 | amd64/arm64 | A2/A3/A5 | ubuntu:24.04 | Python:3.13、CANN:9.0.0、torch:2.11.0、torch-npu:2.11.0rc3、triton-ascend:3.2.1、sglang:0.5.11、vllm:0.19.1、vllm-ascend:v0.19.1rc1、mindspeed:26.0.0、mindie:v3.0.0 | 2026-05 | 历史版本 |
| v3.5 | amd64/arm64 | A2/A3 | ubuntu:24.04 | openclaw:2026.4.5、transformers:5.3.0、sglang:0.5.10rc1、vllm:0.18.0、vllm-ascend:v0.18.0rc1、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.1 | 2026-04-05 | 历史版本 |
| v3.4 | amd64/arm64 | A2/A3 | ubuntu:24.04 | openclaw:2026.3.28、transformers:5.3.0、sglang:0.5.10rc1、vllm:0.17.0、vllm-ascend:v0.17.0rc1、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.1 | 2026-03-30 | 历史版本 |
| v3.3 | amd64/arm64 | A2/A3 | ubuntu:24.04 | transformers:5.3.0、sglang:0.5.9rc1、vllm:0.17.0、vllm-ascend:v0.17.0rc1、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.1 | 2026-03-25 | 历史版本 |
| v3.2 | amd64/arm64 | A2/A3 | ubuntu:24.04 | transformers:4.57.6、sglang:0.5.9、vllm:0.14.1、vllm-ascend:v0.14.04c1、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.1 | 2026-03-10 | 历史版本 |
| v3.1 | amd64/arm64 | A2/A3 | ubuntu:24.04 | transformers:4.57.6、sglang:0.5.9、vllm:0.14.1、vllm-ascend:v0.14.04c1、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.0 | 2026-02-26 | 历史版本 |
| v3.0 | amd64/arm64 | A2/A3 | ubuntu:24.04 | transformers:5.2.0、sglang:0.5.9、vllm:0.14.1、vllm-ascend:v0.14.04c1、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.0 | 2026-02-26 | 历史版本 |
| v2.8 | amd64/arm64 | 已下线 | ubuntu:24.04 | sglang:0.5.5.post3、vllm:0.13.0、mindspeed:2.2.0、mindie:2.2.rc1、torch:2.8.0、cann:8.3.rc2 | 2026-01-29 | 支持 MOVA 模型 lora 微调和推理 |
| v2.0 | amd64/arm64 | 已下线 | ubuntu:24.04 | sglang:0.5.5.post3、vllm:0.13.0、mindspeed:2.2.0、mindie:2.2.rc1、torch:2.8.0、cann:8.3.rc2 | 2026-01-09 | 历史版本 |

## 设备镜像构建申请 Issue 模板

如需 A3 或 A5 设备镜像，请提交 Issue 并参考以下模板：

```markdown
### 申请设备镜像构建

**目标设备**：A3 / A5

**镜像版本**：v4.9.4 / 其他

**使用场景**：
简要描述业务场景或模型需求，例如：
- 推理部署：xxx 模型
- 训练任务：xxx 模型微调

**期望交付时间**：YYYY-MM-DD

**其他说明**：
- 是否需要特定软件版本组合
- 是否有性能或兼容性要求
```

## 其它版本（不推荐）

| 镜像版本 | 架构支持 | 设备覆盖 | 操作系统 | 关键软件环境 | 发布日期 | 备注 |
| --- | --- | --- | --- | --- | --- | --- |
| t3.3 | amd64/arm64 | ubuntu:22.04 | sglang:0.5.9rc1、vllm:0.13.0、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.1 | 2026-03-23 | 智动驾驶业务强化学习相关支持 |
