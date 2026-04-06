## **约定**

1. 镜像坐标是固定的`swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest`,`swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:latest` 一直指向的最新版本
2. 软件构建详细信息参考镜像内文件：**/opt/ascend\_install.md**
3. `ascend-torch`、`ascend-mind`、`ascend-infer`等环境软件配套说明参考: **/opt/requirements/ascend-{env}.txt**

## **镜像获取**

**A2**

```bash
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest
```

**A3**

```bash
docker pull swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:latest
```

## **镜像验证报告参考**

## [model-covered-test](https://gitcode.com/Ascend-SACT/ascend-test/blob/main/reports/total-report.md)

<br />

## **镜像全量版本信息**

| 镜像版本   | 架构支持        | 操作系统         | 软件环境                                                                                                                                        | 发布日期       | 备注                           |
| ------ | ----------- | ------------ | ------------------------------------------------------------------------------------------------------------------------------------------- | ---------- | ---------------------------- |
| latest | amd64/arm64 | ubuntu:24.04 | openclaw:2026.4.5、transformers:5.3.0、sglang:0.5.10rc1、vllm:0.18.0、vllm-ascend:v0.18.0rc1、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.1  | 2026-4-5   | 指向v3.5                       |
| v3.5   | amd64/arm64 | ubuntu:24.04 | openclaw:2026.4.5、transformers:5.3.0、sglang:0.5.10rc1、vllm:0.18.0、vllm-ascend:v0.18.0rc1、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.1  | 2026-4-5   | <br />                       |
| v3.4   | amd64/arm64 | ubuntu:24.04 | openclaw:2026.3.28、transformers:5.3.0、sglang:0.5.10rc1、vllm:0.17.0、vllm-ascend:v0.17.0rc1、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.1 | 2026-3-30  | <br />                       |
| v3.3   | amd64/arm64 | ubuntu:24.04 | transformers:5.3.0、sglang:0.5.9rc1、vllm:0.17.0、vllm-ascend:v0.17.0rc1、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.1                     | 2026-3-25  | <br />                       |
| v3.2   | amd64/arm64 | ubuntu:24.04 | transformers:4.57.6、sglang:0.5.9、vllm:0.14.1、vllm-ascend:v0.14.04c1、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.1                       | 2026-3-10  | 暂无                           |
| v3.1   | amd64/arm64 | ubuntu:24.04 | transformers:4.57.6、sglang:0.5.9、vllm:0.14.1、vllm-ascend:v0.14.04c1、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.0                       | 2026-2-26  | 暂无                           |
| v3.0   | amd64/arm64 | ubuntu:24.04 | transformers:5.2.0、sglang:0.5.9、vllm:0.14.1、vllm-ascend:v0.14.04c1、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.0                        | 2026-2-26  | 暂无                           |
| v2.8   | amd64/arm64 | ubuntu:24.04 | sglang:0.5.5.post3、vllm:0.13.0、mindspeed:2.2.0、mindie:2.2.rc1、torch:2.8.0、cann:8.3.rc2                                                      | 2026-01-29 | 支持首个开源音视频一体`MOVA`模型lora微调和推理 |
| v2.0   | amd64/arm64 | ubuntu:24.04 | sglang:0.5.5.post3、vllm:0.13.0、mindspeed:2.2.0、mindie:2.2.rc1、torch:2.8.0、cann:8.3.rc2                                                      | 2026-01-09 | 暂无                           |

<br />

## 其它版本（不推荐）

| 镜像版本 | 架构支持        | 操作系统         | 软件环境                                                                          | 发布日期       | 备注             |
| ---- | ----------- | ------------ | ----------------------------------------------------------------------------- | ---------- | -------------- |
| t3.3 | amd64/arm64 | ubuntu:22.04 | sglang:0.5.9rc1、vllm:0.13.0、mindspeed:2.3.0、mindie:2.3、torch:2.9.0、cann:8.5.1 | 2026-03-23 | 智动驾驶业务强化学习相关支持 |

