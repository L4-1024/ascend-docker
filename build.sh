#!/bin/bash

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$SCRIPT_DIR"
PYTHON_MODULE="build_system.cli.build"
cd "$PROJECT_ROOT"

print_help() {
    echo "Docker 镜像批量构建脚本 — 统一入口（cache → stage → build）"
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
    echo "  --skip-cache                 跳过 Phase 1 缓存准备（假设缓存已就绪）"
    echo "  --skip-stage                 跳过 Phase 2 staging（假设 tmp_versions 已就绪）"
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


# ── Configure BuildKit registry mirrors ──────────────────────────
configure_buildkit_mirrors() {
    local builder_name="${1:-multi-arch-builder}"
    
    # Check if using docker-container driver
    local driver
    driver=$(docker buildx inspect "$builder_name" 2>/dev/null | grep "Driver:" | awk '{print $2}')
    
    if [ "$driver" != "docker-container" ]; then
        return 0
    fi
    
    # Find all BuildKit containers for this builder
    local buildkit_containers
    buildkit_containers=$(docker ps --format '{{.Names}}' | grep "buildx_buildkit_${builder_name}" || true)
    
    if [ -z "$buildkit_containers" ]; then
        echo "警告: 未找到 BuildKit 容器，跳过 mirror 配置" >&2
        return 0
    fi
    
    # Create BuildKit config with mirrors (matching Docker daemon mirrors)
    local buildkit_config
    buildkit_config=$(cat <<EOF
# BuildKit registry configuration for China mainland
[registry."docker.io"]
  mirrors = ["docker.1ms.run", "docker.m.daocloud.io", "mirror.azure.cn"]
EOF
)
    
    # Copy config to all BuildKit containers
    # 注意：BuildKit 不支持 SIGHUP 重载配置，需要重启容器才能生效
    # 但重启会影响正在进行的构建，所以只在首次配置时重启
    while IFS= read -r buildkit_container; do
        [ -z "$buildkit_container" ] && continue
        
        # 检查配置是否已存在且相同
        local existing_config
        existing_config=$(docker exec "$buildkit_container" cat /etc/buildkit/buildkitd.toml 2>/dev/null || echo "")
        
        if [ "$existing_config" = "$buildkit_config" ]; then
            echo "BuildKit registry mirrors 已配置: $buildkit_container"
            continue
        fi
        
        # 写入新配置
        echo "$buildkit_config" | docker exec -i "$buildkit_container" sh -c 'mkdir -p /etc/buildkit && cat > /etc/buildkit/buildkitd.toml'
        
        # 重启容器使配置生效
        echo "重启 BuildKit 容器以应用配置: $buildkit_container"
        docker restart "$buildkit_container" >/dev/null 2>&1
        sleep 2
        
        echo "已配置 BuildKit registry mirrors: $buildkit_container"
    done <<< "$buildkit_containers"
    
}

if [ "$#" -eq 0 ] || [[ "$1" == "-h" ]] || [[ "$1" == "--help" ]]; then
    print_help
    exit 0
fi

# ── Parse shared options ──────────────────────────────────────────
arch=""
device="all"
skip_cache=0
skip_stage=0
dry_run=0

for arg in "$@"; do
    case "$arg" in
        --dry-run) dry_run=1 ;;
        --skip-cache) skip_cache=1 ;;
        --skip-stage) skip_stage=1 ;;
    esac
done

# Extract --arch / -a value
prev=""
for arg in "$@"; do
    if [[ "$prev" == "--arch" || "$prev" == "-a" ]]; then
        arch="$arg"
        break
    fi
    if [[ "$arg" == --arch=* ]]; then
        arch="${arg#*=}"
        break
    fi
    prev="$arg"
done

# Extract --device / -d value
prev=""
for arg in "$@"; do
    if [[ "$prev" == "--device" || "$prev" == "-d" ]]; then
        device="$arg"
        break
    fi
    if [[ "$arg" == --device=* ]]; then
        device="${arg#*=}"
        break
    fi
    prev="$arg"
done

# Default device
if [ -z "$device" ]; then device="all"; fi

# Extract targets (non-option arguments, skipping option values)
targets=()
skip_next=0
for arg in "$@"; do
    if [ "$skip_next" -eq 1 ]; then
        skip_next=0
        continue
    fi
    case "$arg" in
        --device|--arch|-d|-a|-w|--workers)
            skip_next=1
            ;;
        --device=*|--arch=*|--workers=*)
            # 选项值在同一个参数中，不需要跳过
            ;;
        -*)
            # 其他选项，不需要跳过
            ;;
        *)
            targets+=("$arg")
            ;;
    esac
done

# Join targets with unit separator for passing to Python
targets_joined=""
if [ "${#targets[@]}" -gt 0 ]; then
    targets_joined="$(printf '%s\x1f' "${targets[@]}")"
    targets_joined="${targets_joined%$'\x1f'}"
fi


# 始终使用 docker-container driver 的 builder 以支持 registry cache
# 如果 multi-arch-builder 不存在，创建它
if ! docker buildx inspect multi-arch-builder >/dev/null 2>&1; then
    echo "创建 multi-arch-builder (docker-container driver)..."
    docker buildx create         --name multi-arch-builder         --driver docker-container         --driver-opt env.BUILDKIT_PROGRESS=plain         --use         >/dev/null 2>&1 || true
fi
docker buildx use multi-arch-builder >/dev/null 2>&1 || true

# ── Prepare cache directory ───────────────────────────────────────
cache_dir="${ASCEND_ARTIFACT_CACHE_DIR:-$PROJECT_ROOT/tmp}"
mkdir -p "$cache_dir"
export ASCEND_ARTIFACT_CACHE_DIR="$(cd "$cache_dir" && pwd)"


# ── Phase 1: Cache preparation ───────────────────────────────────
if [ "$skip_cache" -eq 0 ] && [ "$dry_run" -eq 0 ]; then
    echo "============================================================"
    echo "Phase 1/3: Preparing artifact cache"
    echo "============================================================"
    mkdir -p "$PROJECT_ROOT/logs/cache"
    cache_log="$PROJECT_ROOT/logs/cache/run.log"

    export _CACHE_PROJECT_ROOT="$PROJECT_ROOT"
    export _CACHE_ARCH="$arch"
    export _CACHE_DEVICE="$device"
    export _CACHE_LIST_ONLY="0"
    export _CACHE_TARGETS="$targets_joined"

    set +e
    python3 -m build_system.cli.cache 2>&1 | tee -a "$cache_log"
    rc=${PIPESTATUS[0]}
    set -e
    if [ "$rc" -ne 0 ]; then
        echo "错误: Phase 1 缓存准备失败 (rc=$rc)，请检查 $cache_log" >&2
        exit "$rc"
    fi
fi

# ── Phase 2: Staging (symlinks into tmp_versions) ────────────────
if [ "$skip_stage" -eq 0 ] && [ "$dry_run" -eq 0 ]; then
    echo "============================================================"
    echo "Phase 2/3: Staging artifacts into tmp_versions/"
    echo "============================================================"
    mkdir -p "$PROJECT_ROOT/logs/stage"
    stage_log="$PROJECT_ROOT/logs/stage/run.log"

    export _STAGE_PROJECT_ROOT="$PROJECT_ROOT"
    export _STAGE_ARCH="$arch"
    # stage uses a2 as default for npu; gpu for gpu
    stage_device="$device"
    if [ "$device" = "all" ]; then
        stage_device="a2"
    fi
    export _STAGE_DEVICE="$stage_device"
    export _STAGE_TARGETS="$targets_joined"

    set +e
    python3 -m build_system.cli.stage 2>&1 | tee -a "$stage_log"
    rc=${PIPESTATUS[0]}
    set -e
    if [ "$rc" -ne 0 ]; then
        echo "错误: Phase 2 staging 失败 (rc=$rc)，请检查 $stage_log" >&2
        exit "$rc"
    fi
fi

# ── Configure BuildKit mirrors ─────────────────────────────────
configure_buildkit_mirrors

# ── Phase 3: Docker build ────────────────────────────────────────
echo "============================================================"
echo "Phase 3/3: Building Docker images"
echo "============================================================"

# Filter out build.sh-only flags before forwarding to Python build CLI
build_args=()
for arg in "$@"; do
    case "$arg" in
        --skip-cache|--skip-stage) ;;
        *) build_args+=("$arg") ;;
    esac
done

exec python3 -m "$PYTHON_MODULE" "${build_args[@]}"
