# FAQ

## 当前默认发布哪个镜像标签？

当前 NPU 最终发布层是 `10-ascend-latest`，发布镜像格式是：

```text
swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-{device}-ubuntu:{tag}
```

`device` 支持 `a2`、`a3`、`a5`。默认 `tag` 来自 `config/artifacts/global-config.json` 的 `GLOBAL_TAG`，当前是 `v4.0`。`config/layers/npu.json` 当前只配置 `${GLOBAL_TAG}`；`latest` 需要通过 `./build.sh release` 显式发布。

发布前可先执行 `./build.sh release --dry-run` 查看 a2/a3/a5 的源镜像和 `latest` 目标。实际 `./build.sh release` 只移动 registry manifest 元数据，不重新构建镜像层。

## NPU 构建链路是什么？

公共目标 `npu` 展开为：

```text
1,2,4,5,6,7,8,9,10
```

其中 `1,2,4,5,6,7` 是跨 A2/A3/A5 共享层，`8,9,10` 是设备分叉层。第 8 层安装设备 CANN ops，第 9 层安装推理基线，第 10 层做轻量 release patch、刷新镜像元数据并导出最终 requirements 快照。

## 为什么 CANN 被拆成 common 和 device ops？

CANN toolkit 和 NNAL 在 A2/A3/A5 之间可复用，归属 `5-cann-torch`，输入路径是：

```text
cache/cann_common/${CANN_VERSION}/${TARGETARCH}/
```

设备 ops 随 A2/A3/A5 不同，归属 `8-ascend-device`，输入路径是：

```text
cache/cann_device_ops/${CANN_VERSION}/${TARGETARCH}/${DEVICE}/${CANN_OPS_PACKAGE}_*.run
```

这样可以让大块公共 CANN 层跨设备复用，只把真正设备相关的 ops 放到较薄的设备层里。

## 本地 `cache/` 缓存必须放在哪里？

Dockerfile 的 `COPY cache/...` 读取的是发起构建机器上的 build context，不是远端 BuildKit 节点的本地磁盘。多架构构建前，amd64 和 arm64 所需产物都应由 `cache.sh` 或 `build_system/artifacts/manager.py` 准备到仓库根目录的 `cache/` 下。

典型路径包括：

```text
cache/uv/${UV_VERSION}/${TARGETARCH}/
cache/torch_npu/${TORCH_NPU_VERSION}/${TARGETARCH}/
cache/triton_ascend/${TRITON_ASCEND_VERSION}/${TARGETARCH}/
cache/vllm_ascend/${VLLM_ASCEND_VERSION}/${TARGETARCH}/${DEVICE}/
```

## 为什么不在 Dockerfile 里直接下载或源码编译？

当前工程采用两阶段设计：宿主机先准备可复用 artifact，Dockerfile 再从本地缓存 deterministic install。这样可以减少重复下载、避免源码编译反复消耗时间，并让 A2/A3/A5、amd64/arm64 尽量复用相同产物。

新增大体积、网络敏感或源码构建的软件时，优先在 `config/artifacts/<layer>/download.json` 或 `build.json` 中声明，再由 Dockerfile 消费 `cache/` 产物。

## `requirements/10-ascend-latest/latest.txt` 怎么用？

最终 release patch 文件支持按环境分段：

```text
[ascend-torch]
package-for-torch

[ascend-mind]
package-for-mind

[ascend-infer]
package-for-infer

[all]
package-for-all-envs
```

没有分段的条目按 `[all]` 处理。安装完成后，第 10 层会集中导出：

```text
/opt/requirements/ascend-torch.txt
/opt/requirements/ascend-mind.txt
/opt/requirements/ascend-infer.txt
```

## `conda activate` 报 hook 文件不存在怎么办？

这通常是 conda 环境被 clone 或分层复制后，`etc/conda/activate.d`、`deactivate.d` 下的 hook symlink 指向了不存在的包缓存文件。当前镜像构建中通过 `config/scripts/materialize_conda_env_hooks.sh` 在 `ascend-torch`、`ascend-mind`、`ascend-infer` 环境构建后把 hook symlink 实体化，避免运行时激活环境失败。

如果排查旧镜像，可在容器内检查：

```bash
find /opt/mamba/envs/ascend-infer/etc/conda -xtype l -print
```

当前 Dockerfile 应在每个 clone 出来的环境后执行 `materialize_conda_env_hooks.sh`。

## 为什么 `codex`、`node`、`omx` 在非登录命令里找不到？

登录 shell 会读取 `/etc/profile.d/myenv.sh`，但非登录 SSH 命令、某些 CI 执行器或 `docker exec <cmd>` 不一定加载该文件。当前工程把 Node runtime 放在系统可检索路径，并通过基础层/agent 层配置常用工具路径。验证时可以分别检查：

```bash
bash -lc 'command -v codex node omx'
sh -c 'command -v node || true'
```

需要稳定执行复杂命令时，建议使用登录 shell：

```bash
bash -lc 'codex --version'
```

## 如何选择构建 worker 数？

默认 `--workers` 是 2，适合普通单机或不确定资源的场景。全设备发布构建建议使用 4，以便在共享层和设备层之间获得更好的吞吐，同时避免源码 wheel 构建、Docker buildx 和 registry push 同时把机器打满。

示例：

```bash
python -m build_system.cli.build --device all --workers 4 npu
```

## 如何验证当前配置会构建什么？

使用 dry-run 可以只看计划，不下载、不构建：

```bash
python -m build_system.cli.build --dry-run --device all --arch amd64 npu
```

当前预期是共享层 `1,2,4,5,6,7` 只构建一次，设备层 `8,9,10` 分别构建 A2/A3/A5，最终 release 镜像为 `ascend-a2-ubuntu:v4.0`、`ascend-a3-ubuntu:v4.0`、`ascend-a5-ubuntu:v4.0`。

## 容器内如何做快速冒烟验证？

第 10 层内置 `ascend-container-smoke`：

```bash
ascend-container-smoke
ascend-container-smoke --json
ascend-container-smoke --checks all
```

无 NPU 的 CI 或镜像扫描场景可以使用：

```bash
ascend-container-smoke --skip-device
```

`--skip-device` 只表示跳过需要可见 NPU 的检查，不代表真实设备验证通过。
