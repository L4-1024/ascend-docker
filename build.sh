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
    echo "  5        叠加cann镜像构建"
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


# ── Multi-node native builder ─────────────────────────────────────
# 双节点原生构建: amd64 走本机, arm64 走远程 ARM 服务器原生执行(不再 QEMU 模拟)。
# ARM 节点 SSH 端点由环境变量 ARM64_NODE_SSH 提供(回退 global-config.json 的 build.arm64_node_ssh)。
# 节点按平台 pinning: 本机仅 linux/amd64, 远程仅 linux/arm64 —— 本机不声明 arm64 即不会回退 QEMU。
# 不强制 --bootstrap: buildx 按目标平台惰性启动各节点 buildkitd, 故 -a amd64 单架构构建不要求 ARM 在线;
# 仅 arm64/多架构构建会拉起远程 buildkitd, ARM 不可达时该次构建失败(符合"直接替换, 不回退 QEMU")。
resolve_env_placeholder() {
    # 展开 ${VAR} 与 ${VAR:-default} 形式的占位符(用于读取 global-config.json 中的占位值)
    local val="$1"
    while [[ "$val" =~ (.*)\$\{([A-Za-z_][A-Za-z0-9_]*)(:-([^}]*))?\}(.*) ]]; do
        local pre="${BASH_REMATCH[1]}" name="${BASH_REMATCH[2]}" default="${BASH_REMATCH[4]}" post="${BASH_REMATCH[5]}"
        local repl="${!name:-$default}"
        val="${pre}${repl}${post}"
    done
    printf '%s' "$val"
}

ensure_multi_node_builder() {
    local builder_name="multi-arch-builder"
    local ctx_name="arm64-node"

    # 1. 解析 ARM SSH 端点: env 优先, 回退 global-config.json
    local arm_ssh="${ARM64_NODE_SSH:-}"
    if [ -z "$arm_ssh" ] && command -v jq >/dev/null 2>&1; then
        local cfg="$PROJECT_ROOT/config/artifacts/global-config.json"
        if [ -f "$cfg" ]; then
            local raw
            raw=$(jq -r '.build.arm64_node_ssh // empty' "$cfg" 2>/dev/null || true)
            arm_ssh="$(resolve_env_placeholder "$raw")"
        fi
    fi
    if [ -z "$arm_ssh" ]; then
        echo "错误: 未配置 ARM64 原生节点 SSH 端点。" >&2
        echo "   请设置 ARM64_NODE_SSH=ssh://user@host[:port] (或在 config/artifacts/global-config.json 的 build.arm64_node_ssh 配置)" >&2
        exit 1
    fi

    # 2. 写 buildkitd.toml (含 docker.io 镜像源), 创建时通过 --buildkitd-config 注入两个节点
    mkdir -p "$PROJECT_ROOT/logs"
    local bk_config="$PROJECT_ROOT/logs/buildkitd.toml"
    cat > "$bk_config" <<'EOF'
# BuildKit registry configuration for China mainland
[registry."docker.io"]
  mirrors = ["docker.1ms.run", "docker.m.daocloud.io", "mirror.azure.cn"]
EOF

    # 3. 幂等创建/更新远程 docker context (endpoint 变化时重建)
    local cur_ep
    cur_ep=$(docker context inspect "$ctx_name" --format '{{.Endpoints.docker.Host}}' 2>/dev/null || true)
    if [ -n "$cur_ep" ] && [ "$cur_ep" != "$arm_ssh" ]; then
        docker context rm "$ctx_name" >/dev/null 2>&1 || true
        cur_ep=""
    fi
    if [ -z "$cur_ep" ]; then
        docker context create "$ctx_name" --docker "host=$arm_ssh" >/dev/null 2>&1 || {
            echo "错误: 创建远程 docker context 失败: $ctx_name -> $arm_ssh" >&2
            exit 1
        }
    fi

    # 4. 探测现有 builder 是否已是期望的双节点配置(2 节点 + 含 arm64-node endpoint)
    local inspect_out ep_count has_arm_node
    inspect_out=$(docker buildx inspect "$builder_name" 2>/dev/null || true)
    # 注意: grep -c 在 0 匹配时返回退出码 1, 在 set -e 下会杀死脚本, 故加 || true
    ep_count=$(printf '%s\n' "$inspect_out" | grep -c 'Endpoint:' || true)
    has_arm_node=$(printf '%s\n' "$inspect_out" | grep -c "Endpoint:[[:space:]]*${ctx_name}" || true)
    ep_count=${ep_count:-0}
    has_arm_node=${has_arm_node:-0}

    if [ "$ep_count" -eq 2 ] && [ "$has_arm_node" -ge 1 ]; then
        docker buildx use "$builder_name" >/dev/null 2>&1 || true
        return 0
    fi

    # 5. 重建 builder: 本机节点 pin amd64 + 远程节点 pin arm64
    echo "创建双节点原生 builder ${builder_name} (amd64 本机 + arm64 ${arm_ssh})..."
    docker buildx rm "$builder_name" >/dev/null 2>&1 || true
    docker buildx create \
        --name "$builder_name" \
        --driver docker-container \
        --driver-opt env.BUILDKIT_PROGRESS=plain \
        --buildkitd-config "$bk_config" \
        --platform linux/amd64 \
        --node "${builder_name}0" \
        unix:///var/run/docker.sock \
        --use >/dev/null 2>&1 || {
            echo "错误: 创建本机 amd64 节点失败" >&2
            exit 1
        }
    docker buildx create \
        --append \
        --name "$builder_name" \
        --driver docker-container \
        --driver-opt env.BUILDKIT_PROGRESS=plain \
        --buildkitd-config "$bk_config" \
        --platform linux/arm64 \
        --node "${builder_name}1" \
        "$ctx_name" >/dev/null 2>&1 || {
            echo "错误: 追加远程 arm64 节点失败 (context=$ctx_name, endpoint=$arm_ssh)" >&2
            exit 1
        }
    docker buildx use "$builder_name" >/dev/null 2>&1 || true
}

ensure_multi_node_builder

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

# ── Phase 2: Staging (hardlinks into tmp_versions) ────────────────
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

# ── BuildKit mirrors ─────────────────────────────────────────────
# registry mirror 已在 ensure_multi_node_builder 中通过 --buildkitd-config 注入两个节点,
# 无需事后 docker exec 配置(远程节点容器本机不可见, 旧方式触达不到)。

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
