#!/bin/bash

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$SCRIPT_DIR"
PYTHON_MODULE="build_system.cli.build"
cd "$PROJECT_ROOT"

print_help() {
    echo "Docker 镜像批量构建脚本"
    echo ""
    echo "用法: $0 [选项] [构建目标...]"
    echo ""
    echo "构建目标:"
    echo "  1        ubuntu基础镜像"
    echo "  2        叠加python镜像构建"
    echo "  3        叠加node工具层"
    echo "  4        叠加cuda镜像构建（GPU）"
    echo "  5        叠加cann镜像构建，并提供ascend-torch环境"
    echo "  6        叠加python-base共享依赖"
    echo "  7        叠加ascend mind系列软件镜像构建"
    echo "  8        叠加验证与临时导出等共享runtime内容"
    echo "  9        设备分叉和镜像元信息承接层"
    echo "  10       latest增量补丁和最终发布层"
    echo "  npu      构建npu相关镜像 [1,2,3,5,6,7,8,9,10]"
    echo "  gpu      构建gpu相关镜像 [1,2,4]"
    echo "  release  基于当前版本发布并推送 a2/a3/a5 的 latest 镜像元数据"
    echo ""
    echo "选项:"
    echo "  -a, --arch {amd64,arm64}    指定构建的目标架构，若不指定则使用默认多架构配置"
    echo "  -d, --device {gpu,a2,a3,a5,all}  指定设备类型，默认为 all"
    echo "  -p, --parallel               启用并行构建模式（默认启用）"
    echo "  --no-parallel                禁用并行构建模式，使用串行构建"
    echo "  -w, --workers WORKERS        并行构建的最大工作线程数，默认为2；全设备发布构建建议设置为4"
    echo "  --dry-run                    只输出构建计划，不下载依赖且不执行 docker build"
    echo "  --force                      即使目标镜像已存在也强制重新构建"
    echo "  -h, --help                   显示帮助信息并退出"
    echo ""
}

check_dependencies() {
    if ! command -v python3 &> /dev/null; then
        echo "错误: python3 命令未安装"
        exit 1
    fi
    
    if ! python3 -c "import importlib; importlib.import_module('$PYTHON_MODULE')" &> /dev/null; then
        echo "错误: Python构建模块不可导入: $PYTHON_MODULE"
        exit 1
    fi
    
    if ! command -v docker &> /dev/null; then
        echo "错误: docker 命令未安装"
        exit 1
    fi
    
    if ! docker buildx version &> /dev/null; then
        echo "错误: docker buildx 未安装"
        exit 1
    fi
    
    if ! command -v jq &> /dev/null; then
        echo "警告: jq 命令未安装，部分功能可能受限"
    fi
}

check_dependencies

prepare_docker_config() {
    local default_config="${DOCKER_CONFIG:-$HOME/.docker}"
    local activity_dir="$default_config/buildx/activity"

    if [ -w "$activity_dir" ] && touch "$activity_dir/.ascend-docker-write-test" 2>/dev/null; then
        rm -f "$activity_dir/.ascend-docker-write-test"
        return
    fi

    local fallback_config="/tmp/ascend-docker-config"
    mkdir -p "$fallback_config"
    if [ -d "$default_config" ]; then
        cp -a "$default_config/." "$fallback_config/" 2>/dev/null || true
    fi
    mkdir -p "$fallback_config/buildx/activity"
    export DOCKER_CONFIG="$fallback_config"
    echo "警告: Docker 配置目录不可写，已使用临时 DOCKER_CONFIG=$DOCKER_CONFIG"
}

prepare_docker_config

if [ "$#" -eq 0 ] || [[ "$1" == "-h" ]] || [[ "$1" == "--help" ]]; then
    print_help
    exit 0
fi

uses_arch_build=false
for arg in "$@"; do
    if [[ "$arg" == "--arch" || "$arg" == "-a" || "$arg" == --arch=* ]]; then
        uses_arch_build=true
        break
    fi
done

if [ "$uses_arch_build" = true ]; then
    docker buildx use default >/dev/null
fi

exec python3 -m "$PYTHON_MODULE" "$@"
