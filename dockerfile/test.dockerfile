# 选择支持多架构的基础镜像（alpine官方镜像支持amd64/arm64等）
FROM swr.cn-south-1.myhuaweicloud.com/ascendhub/ubuntu:24.04-base

# 可选：定义架构参数（方便后续适配不同架构）
ARG TARGETARCH  # Docker Buildx自动注入的架构变量,值为amd64/arm64等
ARG TARGETOS    # 自动注入的系统变量,值为linux

# 写入测试文件（跨架构无差异操作）
RUN echo "Hello from ${TARGETOS}/${TARGETARCH} architecture" > /app.txt

# 容器启动命令
CMD ["cat", "/app.txt"]
