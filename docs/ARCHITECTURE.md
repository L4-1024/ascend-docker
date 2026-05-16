# 架构设计文档

## 1. 项目架构概述

ascend-docker 项目采用模块化、分层的架构设计，围绕昇腾硬件平台构建容器镜像。项目的核心目标是提供开箱即用、一站式、可复现、可持续演进的昇腾容器镜像能力。

### 1.1 架构层次

项目架构分为以下几个层次：

| 层次 | 名称 | 描述 | 对应文件 |
|------|------|------|----------|
| 1 | 基础层 | Ubuntu 操作系统 | dockerfiles/1-ubuntu.dockerfile |
| 2 | 环境层 | Python 环境 | dockerfiles/2-python.dockerfile |
| 3 | CUDA层 | CUDA PyTorch 环境 | dockerfiles/3-cuda-torch.dockerfile |
| 4 | 核心层 | Ascend Torch 环境 | dockerfiles/4-ascend-torch.dockerfile |
| 5 | 框架层 | Ascend Mind 和 Ascend Infer 环境 | dockerfiles/5-ascend-mind.dockerfile<br>dockerfiles/6-ascend-infer.dockerfile |
| 6 | 应用层 | Ascend Agent 基础工具层和 Ascend runtime 发布层 | dockerfiles/7-ascend-agent.dockerfile<br>dockerfiles/8-ascend-runtime.dockerfile |

### 1.2 架构图

```mermaid
flowchart TD
    %% 最底层：昇腾硬件
    subgraph "Layer 1: 昇腾硬件"
        AscendHardware["昇腾 A2/A3 硬件"]
    end

    %% 第二层：操作系统
    subgraph "Layer 2: Ubuntu 基础镜像"
        OperationSystem["Ubuntu 24.04 (amd64/arm64)"]
    end

    %% 第三层：基础软件栈
    subgraph "Layer 3: Python 环境"
        Python["Python 3.11"]
    end

    %% 第四层：CUDA环境
    subgraph "Layer 4: CUDA 环境"
        CUDA["CUDA"]
    end

    %% 第五层：Ascend Torch环境
    subgraph "Layer 5: Ascend Torch 环境"
        AscendTorch["Ascend Torch"]
    end

    %% 第六层：框架层
    subgraph "Layer 6: 框架环境"
        AscendMind["Ascend Mind"]
        AscendInfer["Ascend Infer"]
    end

    %% 最顶层：代理服务
    subgraph "Layer 7: 智能体环境"
        AscendAgent["Ascend Agent"]
    end

    %% 依赖关系
    AscendHardware --> OperationSystem
    OperationSystem --> Python
    Python --> CUDA
    CUDA --> AscendTorch
    AscendTorch --> AscendMind
    AscendTorch --> AscendInfer
    AscendMind --> AscendAgent
    AscendInfer --> AscendAgent
```

## 2. 核心组件

### 2.1 构建系统

- **build.py**：CLI 入口层，负责参数解析、目标展开和构建策略选择
- **build_context.py**：构建上下文层，集中管理项目路径、配置文件和软件清单缓存
- **image_planner.py**：镜像规划层，负责镜像命名、基础镜像解析、构建参数和 Docker 命令生成
- **build_runner.py**：构建执行层，负责依赖预下载、构建元信息输出、Docker 命令执行和日志落盘
- **parallel_builder.py**：支持并行构建，提高构建效率
- **multi_device_builder.py**：支持多设备类型的构建
- **config_manager.py**：管理配置文件和环境变量
- **dependency_manager.py**：管理构建依赖
- **tools.py**：提供构建前的软件下载和缓存等工具能力

### 2.2 配置系统

- **config.json**：定义构建不同层次镜像的依赖关系
- **software.json**：定义软件栈的名称和版本

### 2.3 依赖管理

- **requirements/common.txt**：通用依赖
- **requirements/ascend-infer.txt**：推理环境依赖
- **requirements/ascend-mind.txt**：Mind环境依赖
- **requirements/amd64.txt**：AMD64架构依赖
- **requirements/exclude.txt**：排除依赖

### 2.4 测试系统

- **test/test_build_logic.py**：构建逻辑测试
- **test/test_multi_device.py**：多设备测试
- **test/test_log_separation.py**：日志分离测试
- **test/test_refactored_build.py**：重构构建测试

## 3. 构建流程

### 3.1 构建步骤

1. **准备构建环境**：安装Docker和Docker Buildx插件
2. **配置构建参数**：指定架构、设备类型、并行构建等参数
3. **下载依赖**：下载CANN、torch_npu等依赖包
4. **构建基础镜像**：构建Ubuntu基础镜像
5. **构建环境镜像**：构建Python环境镜像
6. **构建核心镜像**：构建Ascend Torch环境镜像
7. **构建框架镜像**：构建Ascend Mind和Ascend Infer环境镜像
8. **构建应用镜像**：构建Ascend Agent环境镜像
9. **推送镜像**：推送构建完成的镜像到仓库

### 3.2 构建模式

- **串行构建**：按照依赖顺序依次构建每个镜像
- **并行构建**：同时构建多个不相互依赖的镜像
- **多设备构建**：同时构建不同设备类型的镜像

## 4. 配置管理

### 4.1 配置文件结构

- **config.json**：定义镜像构建的配置，包括索引、名称、软件列表、基础镜像等
- **software.json**：定义软件栈的版本信息

### 4.2 环境变量

- **CANN_VERSION**：CANN版本
- **MAMBA_ENV**：mamba环境名称
- **DEVICE**：设备类型（a2/a3/a5）
- **TARGETARCH**：目标架构（amd64/arm64）

## 5. 镜像管理

### 5.1 镜像命名规范

- **基础镜像**：`swr.cn-north-4.myhuaweicloud.com/ascend-sact/ubuntu:24.04-base`
- **发布镜像**：`swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-{device}-ubuntu:{tag}`
- **开发镜像**：`swr.cn-north-4.myhuaweicloud.com/ascend-sact/{software}-{version}:{tag}`

### 5.2 镜像版本管理

- **latest**：指向最新版本
- **vX.Y**：语义化版本号
- **{tag}-{arch}**：特定架构的版本

## 6. 扩展性设计

### 6.1 新增软件栈

1. 在 `software.json` 中添加软件栈信息
2. 在 `config.json` 中添加构建配置
3. 创建对应的 Dockerfile
4. 在 `requirements` 目录中添加依赖文件

### 6.2 新增设备类型

1. 在 `config_manager.py` 中添加设备类型支持
2. 在 Dockerfile 中添加设备特定的配置
3. 在构建脚本中添加设备类型参数

### 6.3 新增架构支持

1. 在构建脚本中添加架构支持
2. 在 Dockerfile 中添加架构特定的配置
3. 确保依赖包支持新架构

## 7. 性能优化

### 7.1 构建性能

- **并行构建**：使用多线程并行构建
- **缓存优化**：使用 Docker Buildx 缓存
- **依赖预下载**：提前下载依赖包

### 7.2 镜像性能

- **多阶段构建**：减小镜像大小
- **层优化**：合理组织 Dockerfile 指令
- **清理临时文件**：减少镜像大小

### 7.3 运行时性能

- **环境变量优化**：合理配置环境变量
- **依赖管理**：减少不必要的依赖
- **资源配置**：合理配置容器资源

## 8. 维护策略

### 8.1 版本管理

- **语义化版本**：使用 vX.Y.Z 版本号
- **分支管理**：main 分支用于稳定版本，dev 分支用于开发
- **标签管理**：使用标签标记重要版本

### 8.2 问题排查

- **日志管理**：详细的构建日志
- **健康检查**：容器健康检查
- **错误处理**：完善的错误处理机制

### 8.3 持续集成

- **CI/CD**：使用 GitHub Actions 或 GitCode CI
- **自动化测试**：自动运行测试用例
- **自动构建**：定期构建最新版本
