# 基于灵镜（ascend-docker）5 分钟扩展自定义业务/算子镜像

推荐采用 **“纯净基座 + 薄扩展层”** 模式：不改动上游 Layer 1–8，仅在最新已验证基座（如 `ascend-a2-ubuntu:v4.9.2`）之上叠加你的专属依赖或自定义算子。

## 使用步骤

1. 复制本目录作为你的独立项目扩展目录：
   ```bash
   cp -r examples/custom-layer-template /path/to/my-ascend-app-docker
   ```
2. 编辑 `Dockerfile.example`，按需安装额外的 `.whl` 或 CANN 自定义算子包（建议使用 `--exclude npu-exclude.txt` 避免覆盖基座的 `torch` / `torch-npu`）。
3. 构建并运行内置实机自检：
   ```bash
   docker build -f Dockerfile.example \
     --build-arg BASE_IMAGE=swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:v4.9.2 \
     -t my-ascend-app:v1.0 .
   ```
