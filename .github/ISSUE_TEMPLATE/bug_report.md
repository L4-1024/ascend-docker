---
name: Bug Report（镜像或构建问题）
about: 反馈镜像运行报错、依赖冲突或构建失败
labels: bug
---

### 环境信息
- **镜像 Tag**：（例如 `ascend-a2-ubuntu:v4.9.2`）
- **硬件与架构**：（例如 Ascend 910B / A2, `amd64` 或 `arm64`）
- **宿主机驱动 / 固件版本**：（`npu-smi info` 输出）

### 复现步骤
1. 启动命令或构建命令
2. 执行的操作

### 报错日志与自检输出
请附上 `verify-ascend-image --mode runtime-npu` 或关键报错日志：
```text
（粘贴日志）
```
