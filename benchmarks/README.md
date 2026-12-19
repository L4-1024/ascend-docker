# 灵镜实机烟测与性能基准（Benchmarks）

本目录提供标准化的容器实机烟测与基础算力基准脚本，用于为每个 Release 提供**公开可复现的性能与稳定性背书**。

## 快速运行（单卡 910B / A2 示例）

```bash
docker run --rm --net=host --ipc=host \
  --device=/dev/davinci0 --device=/dev/davinci_manager \
  --device=/dev/devmm_svm --device=/dev/hisi_hdc \
  -v /usr/local/Ascend/driver:/usr/local/Ascend/driver:ro \
  -v "$PWD/benchmarks:/benchmarks:ro" \
  swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.9.2 \
  bash /benchmarks/run_smoke_bench.sh
```

## 基准记录模板

| 镜像版本 | 设备 / 架构 | 驱动版本 | `verify-ascend-image` | FP16 MatMul (4096³) TFLOPS | 备注 / 复现 PR |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `v4.9.2` | Ascend 910B (A2) / `amd64` | 待实机回填 | PASS (`build-cpu` 已通过) | 待实机回填 | 欢迎社区贡献实机跑分 PR |
