#!/bin/bash

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$SCRIPT_DIR"
PYTHON_MODULE="build_system.cli.build"
cd "$PROJECT_ROOT"

print_help() {
    echo "Docker 镜像批量构建脚本 — 统一入口（逐层: cache → stage → build）"
    echo ""
    echo "用法: $0 [选项] [构建目标...]"
    echo ""
    echo "构建目标:"
    echo "  1        ubuntu基础镜像"
    echo "  2        叠加python镜像构建"
    echo "  3        叠加node工具层"
    echo "  4        叠加cuda镜像构建（GPU）"
    echo "  5        叠加cann镜像构建"
    echo "  6        叠加通用Python依赖层"
    echo "  7        叠加NPU推理引擎层"
    echo "  8        叠加设备特定CANN算子层"
    echo "  9        发布层：workspace仓库 + latest补丁 + 最终镜像元数据"
    echo ""
    echo "  npu      构建npu相关镜像 [1,2,3,5,6,7,8,9]"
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
    echo "  --list-images, --list        只列出本次会产出的镜像清单（不构建）；加 --exists 标注已存在状态"
    echo "  --force                      即使目标镜像已存在也强制重新构建"
    echo "  --skip-cache                 跳过缓存准备（假设缓存已就绪）"
    echo "  --skip-stage                 跳过 staging（假设 stage 已就绪）"
    echo "  --push                       单架构构建时推送到镜像仓库（等价 SINGLE_ARCH_PUSH=1）"
    echo "  --arch-tag-suffix            单架构构建时为 tag 追加 -<arch> 后缀（等价 ARCH_TAG_SUFFIX=1）"
    echo "  -h, --help                   显示帮助信息并退出"
    echo ""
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
list_images=0

for arg in "$@"; do
    case "$arg" in
        --dry-run) dry_run=1 ;;
        --list-images|--list) list_images=1 ;;
        --skip-cache) skip_cache=1 ;;
        --skip-stage) skip_stage=1 ;;
        --push) export SINGLE_ARCH_PUSH=1 ;;
        --arch-tag-suffix) export ARCH_TAG_SUFFIX=1 ;;
    esac
done

check_dependencies() {
    if ! command -v python3 &> /dev/null; then
        echo "错误: python3 命令未安装" >&2
        exit 1
    fi
    
    if ! python3 -c "import importlib; importlib.import_module('$PYTHON_MODULE')" &> /dev/null; then
        echo "错误: Python构建模块不可导入: $PYTHON_MODULE" >&2
        exit 1
    fi
    
    if [ "$dry_run" -eq 0 ] && [ "$list_images" -eq 0 ]; then
        if ! command -v docker &> /dev/null; then
            echo "错误: docker 命令未安装" >&2
            exit 1
        fi
        
        if ! docker buildx version &> /dev/null; then
            echo "错误: docker buildx 未安装" >&2
            exit 1
        fi
    fi
    
    if ! command -v jq &> /dev/null; then
        echo "警告: jq 命令未安装，部分功能可能受限" >&2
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
    echo "警告: Docker 配置目录不可写，已使用临时 DOCKER_CONFIG=$DOCKER_CONFIG" >&2
}

if [ "$dry_run" -eq 0 ] && [ "$list_images" -eq 0 ]; then
    prepare_docker_config
fi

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
# ARM 节点 SSH 端点由环境变量 ARM64_NODE_SSH 提供(仅在 builder 需要创建/重建时需要, 详见函数内说明)。
# 节点按平台 pinning: 本机仅 linux/amd64, 远程仅 linux/arm64 —— 本机不声明 arm64 即不会回退 QEMU。
# 不强制 --bootstrap: buildx 按目标平台惰性启动各节点 buildkitd, 故 -a amd64 单架构构建不要求 ARM 在线;
# 仅 arm64/多架构构建会拉起远程 buildkitd, ARM 不可达时该次构建失败(符合"直接替换, 不回退 QEMU")。
ensure_multi_node_builder() {
    local builder_name="multi-arch-builder"

    # 1. 若 builder 已存在且为双节点原生配置(含 ssh:// 远程节点), 直接复用 —— 无需 ARM64_NODE_SSH。
    #    这使 builder 一次初始化后, 后续构建不再依赖 ARM64_NODE_SSH 环境变量。
    local inspect_out ep_count has_ssh_node
    inspect_out=$(docker buildx inspect "$builder_name" 2>/dev/null || true)
    # 注意: grep -c 在 0 匹配时返回退出码 1, 在 set -e 下会杀死脚本, 故加 || true
    ep_count=$(printf '%s\n' "$inspect_out" | grep -c 'Endpoint:' || true); ep_count=${ep_count:-0}
    has_ssh_node=$(printf '%s\n' "$inspect_out" | grep -cE 'Endpoint:[[:space:]]*ssh://' || true); has_ssh_node=${has_ssh_node:-0}
    if [ "$ep_count" -ge 2 ] && [ "$has_ssh_node" -ge 1 ]; then
        docker buildx use "$builder_name" >/dev/null 2>&1 || true
        return 0
    fi

    # 2. builder 不存在或配置不正确, 需要(重新)创建: 必须提供 ARM64_NODE_SSH
    local arm_ssh="${ARM64_NODE_SSH:-}"
    if [ -z "$arm_ssh" ]; then
        echo "错误: multi-arch-builder 未初始化为双节点原生 builder, 需要 ARM64_NODE_SSH 来创建。" >&2
        echo "   首次初始化请运行: ARM64_NODE_SSH=ssh://user@arm-host[:port] ./build.sh ..." >&2
        echo "   (builder 创建成功后, 后续构建无需再设置 ARM64_NODE_SSH)" >&2
        exit 1
    fi
    # 归一化: 允许简写 "arm" 或 "user@host", 缺协议前缀时补 ssh://
    case "$arm_ssh" in
        *://*) ;;
        *) arm_ssh="ssh://${arm_ssh}" ;;
    esac

    # 3. buildkitd.toml (docker.io 镜像源), 创建时通过 --buildkitd-config 注入两个节点。
    #    用临时文件, 创建完即删 (配置已烘焙进 buildkitd 容器, 运行时不再读取)。
    local bk_config
    bk_config=$(mktemp) || { echo "错误: 无法创建临时 buildkitd 配置文件" >&2; exit 1; }
    trap 'rm -f "$bk_config"' EXIT
    cat > "$bk_config" <<'EOF'
# BuildKit registry configuration for China mainland
[registry."docker.io"]
  mirrors = ["docker.1ms.run", "docker.m.daocloud.io", "mirror.azure.cn"]
EOF

    # 4. 清理旧方案残留的 docker context (现已改用 raw ssh:// endpoint, 不再依赖 context)
    docker context rm arm64-node >/dev/null 2>&1 || true

    # 5. 重建 builder: 本机节点 pin amd64 + 远程节点 pin arm64
    #    远程节点直接用 ssh:// endpoint (不走 docker context, 避免 context 状态丢失导致 node 失联)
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
        "$arm_ssh" >/dev/null 2>&1 || {
            echo "错误: 追加远程 arm64 节点失败 (endpoint=$arm_ssh)" >&2
            exit 1
        }
    rm -f "$bk_config"
    trap - EXIT
    docker buildx use "$builder_name" >/dev/null 2>&1 || true
}

host_container_arch() {
    case "$(uname -m)" in
        x86_64|amd64) printf '%s\n' amd64 ;;
        aarch64|arm64) printf '%s\n' arm64 ;;
        *) printf '%s\n' "" ;;
    esac
}

ensure_native_single_arch_builder() {
    local target_arch="$1"
    if [ -n "${BUILDX_BUILDER:-}" ]; then
        docker buildx use "${BUILDX_BUILDER}" >/dev/null 2>&1 || true
        return 0
    fi

    local builder_name="native-single-arch-builder"
    if docker buildx inspect "${builder_name}" >/dev/null 2>&1; then
        docker buildx use "${builder_name}" >/dev/null 2>&1 || true
        export BUILDX_BUILDER="${builder_name}"
        return 0
    fi

    echo "单架构原生模式 (${target_arch}): 初始化本机 docker-container builder ${builder_name} (无需 ARM64_NODE_SSH)..."
    if docker buildx create \
        --name "${builder_name}" \
        --driver docker-container \
        --driver-opt env.BUILDKIT_PROGRESS=plain \
        --platform "linux/${target_arch}" \
        --use >/dev/null 2>&1; then
        export BUILDX_BUILDER="${builder_name}"
    else
        echo "警告: 无法创建 docker-container builder，回退到默认 Docker builder" >&2
        export BUILDX_BUILDER="default"
    fi
}

# list-images / dry-run 是纯查询与规划，不需要 buildx builder / ARM 节点；
# 单架构原生 CI（--arch 与当前宿主机架构一致，或 NATIVE_SINGLE_ARCH=1）直接使用本机 builder，无需双节点组网。
if [ "$list_images" -eq 0 ] && [ "$dry_run" -eq 0 ]; then
    native_arch="$(host_container_arch)"
    if [ -n "$arch" ] && { [ "$arch" = "$native_arch" ] || [ "${NATIVE_SINGLE_ARCH:-0}" = "1" ]; }; then
        ensure_native_single_arch_builder "$arch"
    else
        ensure_multi_node_builder
    fi
fi

# ── Prepare cache directory ───────────────────────────────────────
cache_dir="${ASCEND_ARTIFACT_CACHE_DIR:-$PROJECT_ROOT/cache}"
mkdir -p "$cache_dir"
export ASCEND_ARTIFACT_CACHE_DIR="$(cd "$cache_dir" && pwd)"


# ── Expand targets to ordered layer list ─────────────────────────
# 将 npu/gpu/all 等公共目标展开为有序的层索引列表，用于逐层构建。
expand_target_layers() {
    local targets_str="$1"
    python3 -c "
import sys, os
sys.path.insert(0, '$PROJECT_ROOT')
from build_system.core.context import BuildContext
ctx = BuildContext('$PROJECT_ROOT')
targets_raw = '$targets_str'
targets = [t for t in targets_raw.split('\x1f') if t] if targets_raw else []
if not targets:
    targets = ['npu']
expanded = []
for t in targets:
    if t in ctx.public_targets():
        expanded.extend(ctx.public_target_indices(t))
    else:
        expanded.append(str(t))
# 去重并保持顺序
seen = set()
result = []
for idx in expanded:
    if idx not in seen:
        seen.add(idx)
        result.append(idx)
print(' '.join(result))
"
}

# Filter out build.sh-only flags before forwarding to Python build CLI
build_args=()
for arg in "$@"; do
    case "$arg" in
        --skip-cache|--skip-stage|--push|--arch-tag-suffix) ;;
        *) build_args+=("$arg") ;;
    esac
done

# 计算有序层列表
ordered_layers=($(expand_target_layers "$targets_joined"))


# ── 逐层构建: cache → stage → build ─────────────────────────────
# 每一层独立走完缓存准备、staging、Docker 构建三个阶段后再进入下一层。
# 好处: 早期失败快速暴露、stage 目录按需清理、源码构建产物在对应层才触发。
#
# dry-run / list-images 模式不需要逐层循环，直接交给 build CLI 处理。
if [ "$dry_run" -eq 1 ] || [ "$list_images" -eq 1 ]; then
    exec python3 -m "$PYTHON_MODULE" "${build_args[@]}"
fi

total_layers=${#ordered_layers[@]}
layer_idx=0

for layer in "${ordered_layers[@]}"; do
    layer_idx=$((layer_idx + 1))
    echo ""
    echo "============================================================"
    echo "Layer ${layer_idx}/${total_layers}: ${layer}"
    echo "============================================================"

    # ── Step 1: Cache preparation (这一层需要的缓存产物) ──────────
    if [ "$skip_cache" -eq 0 ] && [ "$dry_run" -eq 0 ] && [ "$list_images" -eq 0 ]; then
        echo "────────────────────────────────────────────────────────────"
        echo "  [1/3] cache  — layer ${layer}"
        echo "────────────────────────────────────────────────────────────"
        mkdir -p "$PROJECT_ROOT/logs/cache"
        cache_log="$PROJECT_ROOT/logs/cache/layer-${layer}.log"

        export _CACHE_PROJECT_ROOT="$PROJECT_ROOT"
        export _CACHE_ARCH="$arch"
        export _CACHE_DEVICE="$device"
        export _CACHE_LIST_ONLY="0"
        export _CACHE_TARGETS="$layer"

        set +e
        python3 -m build_system.cli.cache 2>&1 | tee -a "$cache_log"
        rc=${PIPESTATUS[0]}
        set -e
        if [ "$rc" -ne 0 ]; then
            echo "错误: Layer ${layer} 缓存准备失败 (rc=$rc)，请检查 $cache_log" >&2
            exit "$rc"
        fi
    fi

    # ── Step 2: Staging (这一层的产物 hardlink 到 stage/) ────────
    if [ "$skip_stage" -eq 0 ] && [ "$dry_run" -eq 0 ] && [ "$list_images" -eq 0 ]; then
        echo "────────────────────────────────────────────────────────────"
        echo "  [2/3] stage  — layer ${layer}"
        echo "────────────────────────────────────────────────────────────"
        mkdir -p "$PROJECT_ROOT/logs/stage"
        stage_log="$PROJECT_ROOT/logs/stage/layer-${layer}.log"

        # stage device: 共享层用 a2 即可; 设备相关层需要真实设备名
        stage_device="$device"
        if [ "$device" = "all" ]; then
            stage_device="a2"
        fi
        export _STAGE_PROJECT_ROOT="$PROJECT_ROOT"
        export _STAGE_ARCH="$arch"
        export _STAGE_DEVICE="$stage_device"
        export _STAGE_TARGETS="$layer"
        # 逐层模式: 只清理当前层的 stage 目录，保留已 stage 的其他层
        export _STAGE_CLEAN_ALL="0"

        set +e
        python3 -m build_system.cli.stage 2>&1 | tee -a "$stage_log"
        rc=${PIPESTATUS[0]}
        set -e
        if [ "$rc" -ne 0 ]; then
            echo "错误: Layer ${layer} staging 失败 (rc=$rc)，请检查 $stage_log" >&2
            exit "$rc"
        fi
    fi

    # ── Step 3: Docker build (构建这一层的镜像) ──────────────────
    if [ "$dry_run" -eq 0 ] && [ "$list_images" -eq 0 ]; then
        # 单设备模式或显式 --skip-stage 时，避免 runner.py 重复清理并再次 staging；
        # --device all 时由 runner.py 按各设备独立 staging，避免仅 stage a2。
        if [ "$skip_stage" -eq 1 ] || [ "$device" != "all" ]; then
            export ASCEND_SKIP_INTERNAL_STAGE=1
        else
            unset ASCEND_SKIP_INTERNAL_STAGE || true
        fi
        echo "────────────────────────────────────────────────────────────"
        echo "  [3/3] build  — layer ${layer}"
        echo "────────────────────────────────────────────────────────────"

        # 构造这一层的 build CLI 参数: 替换原始目标为当前单层
        layer_build_args=("--device" "$device")
        [ -n "$arch" ] && layer_build_args+=("--arch" "$arch")
        # 透传用户指定的控制参数（--force/--parallel/--workers 等）
        # 跳过 --device/-d 和 --arch/-a 的值（已在上面显式处理）以及原始 target
        _skip_next_layer=0
        _last_was_valued_flag=0
        for arg in "${build_args[@]}"; do
            if [ "$_skip_next_layer" -eq 1 ]; then
                _skip_next_layer=0
                continue
            fi
            # 如果上一个参数是需要值的选项（--workers/-w），当前参数是其值，透传
            if [ "$_last_was_valued_flag" -eq 1 ]; then
                _last_was_valued_flag=0
                layer_build_args+=("$arg")
                continue
            fi
            case "$arg" in
                --device|--arch|-d|-a)
                    # 已在上面显式处理; 跳过其值
                    _skip_next_layer=1
                    ;;
                --device=*|--arch=*)
                    # 带值的选项形式; 跳过
                    ;;
                --workers|-w)
                    # 透传选项及其值
                    layer_build_args+=("$arg")
                    _last_was_valued_flag=1
                    ;;
                -*)
                    # 其他选项（--force, --parallel 等）直接透传
                    layer_build_args+=("$arg")
                    ;;
                *)
                    # 非选项参数 = 原始 target，当前层会替换为单层 target; 跳过
                    ;;
            esac
        done
        layer_build_args+=("$layer")

        set +e
        python3 -m "$PYTHON_MODULE" "${layer_build_args[@]}"
        rc=$?
        set -e
        if [ "$rc" -ne 0 ]; then
            echo "错误: Layer ${layer} Docker 构建失败 (rc=$rc)" >&2
            exit "$rc"
        fi
    fi
done


