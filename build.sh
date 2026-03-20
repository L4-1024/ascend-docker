#!/bin/bash
# 构建脚本主入口

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$SCRIPT_DIR"

# 加载配置文件
CONFIG_FILE="$PROJECT_ROOT/config/config.json"
SOFTWARE_FILE="$PROJECT_ROOT/config/software.json"

# 解析参数
ARCH=""
DEVICE="all"
PARALLEL=true
WORKERS=2
TARGETS=()

print_help() {
    echo "Docker 镜像批量构建脚本"
    echo ""
    echo "用法: $0 [选项] [构建目标...]"
    echo ""
    echo "构建目标:"
    echo "  1        ubuntu基础镜像"
    echo "  2        叠加python镜像构建"
    echo "  3        叠加cuda镜像构建"
    echo "  4        叠加cann镜像构建，并提供ascend-torch环境"
    echo "  5        叠加ascend mind系列软件镜像构建，并提供ascend-mind环境"
    echo "  6        叠加ascend sglang/vllm等软件镜像构建，并提供ascend-infer环境"
    echo "  7        叠加ascend openclaw等智能体软件构建，并提供ascend-agent环境"
    echo "  test     测试镜像"
    echo "  npu      构建npu相关镜像 [1,2,4,5,6,7]"
    echo ""
    echo "选项:"
    echo "  -a, --arch {amd64,arm64}    指定构建的目标架构，若不指定则使用默认多架构配置"
    echo "  -d, --device {a2,a3,all}     指定设备类型，默认为 all（同时构建 a2 和 a3）"
    echo "  -p, --parallel               启用并行构建模式（默认启用）"
    echo "  --no-parallel                禁用并行构建模式，使用串行构建"
    echo "  -w, --workers WORKERS        并行构建的最大工作线程数，默认为2"
    echo "  -h, --help                   显示帮助信息并退出"
    echo ""
}

# 解析命令行参数
while [[ $# -gt 0 ]]; do
    case $1 in
        -a|--arch)
            ARCH="$2"
            shift 2
            ;;
        -d|--device)
            DEVICE="$2"
            shift 2
            ;;
        -p|--parallel)
            PARALLEL=true
            shift
            ;;
        --no-parallel)
            PARALLEL=false
            shift
            ;;
        -w|--workers)
            WORKERS="$2"
            shift 2
            ;;
        -h|--help)
            print_help
            exit 0
            ;;
        *)
            TARGETS+="$1"
            shift
            ;;
    esac
done

# 默认构建目标
if [ ${#TARGETS[@]} -eq 0 ]; then
    TARGETS=("npu")
fi

# 准备构建目标
prepare_build_targets() {
    local targets=()
    for target in "$@"; do
        if [ "$target" = "npu" ]; then
            targets+=("1" "2" "4" "5" "6" "7")
        else
            targets+=("$target")
        fi
    done
    echo "${targets[@]}"
}

# 获取软件版本
get_software_version() {
    local software=$1
    local version=$(jq -r ".${software}.version" "$SOFTWARE_FILE" 2>/dev/null || echo "")
    version=$(eval echo "$version")
    echo "$version"
}

# 获取全局标签
GLOBAL_TAG=$(get_software_version "global_tag")

# 构建单个镜像
build_single_image() {
    local arg=$1
    local arch=$2
    local device=$3
    
    echo "开始构建镜像: $arg，设备类型: $device"
    
    if [ "$arg" = "test" ]; then
        dest_image="swr.cn-north-4.myhuaweicloud.com/ascend-sact/test:v1"
        dockerfile="$PROJECT_ROOT/dockerfiles/test.dockerfile"
        release_image=false
    else
        # 从config.json获取构建参数
        index=$arg
        build_params=$(jq -r ".[] | select(.index == $index)" "$CONFIG_FILE")
        
        if [ -z "$build_params" ]; then
            echo "错误: 未找到索引为 $index 的构建配置"
            return 1
        fi
        
        # 提取参数
        name=$(echo "$build_params" | jq -r ".name")
        softwares=$(echo "$build_params" | jq -r ".softwares[]")
        release_image=$(echo "$build_params" | jq -r ".release_image")
        tag=$(echo "$build_params" | jq -r ".tag // \"\"")
        
        # 解析tag中的环境变量
        tag=$(eval echo "$tag")
        if [ -z "$tag" ]; then
            tag="$GLOBAL_TAG"
        fi
        
        # 构建目标镜像名称
        custom_image_name=$(echo "$build_params" | jq -r ".custom_image_name // \"\"")
        if [ -n "$custom_image_name" ]; then
            # 解析custom_image_name中的环境变量
            custom_image_name=$(eval echo "$custom_image_name")
            dest_image="swr.cn-north-4.myhuaweicloud.com/ascend-sact/${custom_image_name}:${tag}"
            if [ -n "$device" ]; then
                dest_image="swr.cn-north-4.myhuaweicloud.com/ascend-sact/${custom_image_name}-${device}:${tag}"
            fi
        else
            # 构建软件版本列表
            softwares_with_version=()
            for s in $softwares; do
                if [ "$s" = "device_place" ]; then
                    softwares_with_version+=("$device")
                else
                    version=$(get_software_version "$s")
                    if [ -n "$version" ]; then
                        softwares_with_version+=("${s}${version,,}")
                    else
                        softwares_with_version+=("$s")
                    fi
                fi
            done
            dest_image="swr.cn-north-4.myhuaweicloud.com/ascend-sact/$(IFS=-; echo "${softwares_with_version[*]}"):${tag}"
        fi
        
        # 获取Dockerfile路径
        dockerfile="$PROJECT_ROOT/dockerfiles/${index}-${name}.dockerfile"
        
        # 处理设备特定的Dockerfile
        if [ "$index" = "4" ]; then
            ops="ascend910b" 
            if [ "$device" = "a3" ]; then
                ops="ascend910_93"
            fi
            tmp_dockerfile="$PROJECT_ROOT/tmp/tmp-${device}.dockerfile"
            mkdir -p "$PROJECT_ROOT/tmp"
            sed "s/DEVICE_PLACE_HOLDER/${ops}/g" "$dockerfile" > "$tmp_dockerfile"
            dockerfile="$tmp_dockerfile"
        fi
    fi
    
    # 构建系统参数
    system_params=()
    if [ -n "$arch" ]; then
        system_params+=("--platform" "linux/${arch}")
        system_params+=("--load")
    else
        system_params+=("--platform" "linux/amd64,linux/arm64")
        system_params+=("--push")
    fi
    
    # 通用系统参数
    system_params+=("--provenance=false")
    system_params+=("--progress=plain")
    system_params+=("--network=host")
    system_params+=("--memory=64g")
    system_params+=("--memory-swap=-1")
    system_params+=("--cache-from=type=local,src=/root/.cache/docker_buildx")
    system_params+=("--cache-to=type=local,dest=/root/.cache/docker_buildx,mode=max")
    system_params+=("--build-arg" "BUILDKIT_INLINE_CACHE=1")
    system_params+=("--build-arg" "BUILDKIT_KEEP_DIRS=1")
    
    # 镜像构建参数
    image_build_params=()
    image_build_params+=("-t" "$dest_image")
    
    # 处理发布镜像
    if [ "$release_image" = "true" ]; then
        if [ "$device" = "a2" ]; then
            release_image_name="swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:${tag}"
            image_build_params+=("-t" "$release_image_name")
            # 发布latest版本
            latest_image_name="swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest"
            image_build_params+=("-t" "$latest_image_name")
        elif [ "$device" = "a3" ]; then
            release_image_name="swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:${tag}"
            image_build_params+=("-t" "$release_image_name")
            # 发布latest版本
            latest_image_name="swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:latest"
            image_build_params+=("-t" "$latest_image_name")
        fi
    fi
    
    # 获取基础镜像
    get_base_image() {
        local idx=$1
        local arch=$2
        local device=$3
        
        if [ "$idx" = "test" ] || [ "$idx" = "1" ]; then
            echo "swr.cn-south-1.myhuaweicloud.com/ascendhub/ubuntu:24.04-base"
            return
        fi
        
        # 从config.json获取基础镜像配置
        base_params=$(echo "$build_params" | jq -r ".base")
        base_index=$(echo "$base_params" | jq -r ".index")
        base_tag=$(echo "$base_params" | jq -r ".tag // \"\"")
        
        # 解析base_tag中的环境变量
        base_tag=$(eval echo "$base_tag")
        if [ -z "$base_tag" ]; then
            base_tag="$GLOBAL_TAG"
        fi
        
        # 构建基础镜像名称
        base_build_params=$(jq -r ".[] | select(.index == $base_index)" "$CONFIG_FILE")
        base_name=$(echo "$base_build_params" | jq -r ".name")
        base_softwares=$(echo "$base_build_params" | jq -r ".softwares[]")
        
        base_softwares_with_version=()
        for s in $base_softwares; do
            if [ "$s" = "device_place" ]; then
                base_softwares_with_version+=("$device")
            else
                version=$(get_software_version "$s")
                if [ -n "$version" ]; then
                    base_softwares_with_version+=("${s}${version,,}")
                else
                    base_softwares_with_version+=("$s")
                fi
            fi
        done
        
        base_image="swr.cn-north-4.myhuaweicloud.com/ascend-sact/$(IFS=-; echo "${base_softwares_with_version[*]}"):${base_tag}"
        
        echo "$base_image"
    }
    
    base_image=$(get_base_image "$arg" "$arch" "$device")
    
    # 构建参数
    build_args=()
    if [ "$arg" != "test" ]; then
        # 提取构建参数
        arg_params=$(echo "$build_params" | jq -r ".arg // {}")
        if [ "$arg_params" != "{}" ]; then
            keys=$(echo "$arg_params" | jq -r 'keys[]')
            for key in $keys; do
                value=$(echo "$arg_params" | jq -r ".${key}")
                # 解析value中的环境变量
                value=$(eval echo "$value")
                build_args+=("--build-arg" "${key}=${value}")
            done
        fi
    fi
    
    # 构建Docker命令
    docker_cmd=()
    docker_cmd+=("docker" "buildx" "build")
    docker_cmd+=("${system_params[@]}")
    docker_cmd+=("${image_build_params[@]}")
    docker_cmd+=("${build_args[@]}")
    docker_cmd+=("--build-arg" "BASE_IMAGE=${base_image}")
    docker_cmd+=("--build-arg" "DEST_IMAGE=${dest_image}")
    docker_cmd+=("--build-arg" "DEST_DESCRIPTION=")
    docker_cmd+=("--build-arg" "AUTHOR='Liao lile'")
    docker_cmd+=("--build-arg" "DEVICE=${device}")
    docker_cmd+=("-f" "$dockerfile")
    docker_cmd+=("$PROJECT_ROOT")
    
    # 创建日志目录
    logs_dir="$PROJECT_ROOT/logs"
    mkdir -p "$logs_dir"
    
    # 生成日志文件名
    if [[ "$arg" =~ ^[4567]$ ]] && [[ "$device" =~ ^(a2|a3)$ ]]; then
        log_filename="${arg}-${device}.log"
    else
        log_filename="${arg}.log"
    fi
    
    # 执行构建命令
    echo "执行命令: ${docker_cmd[*]}"
    echo "日志文件: $logs_dir/$log_filename"
    
    # 运行Docker构建
    if "${docker_cmd[@]}" > "$logs_dir/$log_filename" 2>&1; then
        echo "镜像 $dest_image 构建成功"
        return 0
    else
        echo "镜像 $dest_image 构建失败，请查看 $log_filename 获取详细信息"
        return 1
    fi
}

# 解析构建目标为有序列表（按依赖顺序）
resolve_build_order() {
    local targets=($1)
    local all_sorted=("1" "2" "4" "5" "6" "7")
    local result=()

    for idx in "${all_sorted[@]}"; do
        for target in "${targets[@]}"; do
            if [ "$target" = "$idx" ]; then
                result+=("$idx")
                break
            fi
        done
    done

    echo "${result[@]}"
}

# 并行构建
build_parallel() {
    local targets=($1)
    local arch=$2
    local device=$3
    local workers=$4

    # 解析为按依赖顺序的有序列表
    local ordered_targets=($(resolve_build_order "${targets[*]}"))

    echo "使用并行构建模式，最大工作线程数: $workers"
    echo "构建顺序: ${ordered_targets[*]}"

    # 按依赖顺序串行执行每个构建
    for target in "${ordered_targets[@]}"; do
        build_single_image "$target" "$arch" "$device"
    done
}

# 多设备构建
build_multi_device() {
    local targets=($1)
    local arch=$2
    local devices=($3)
    local workers=$4

    # 解析为按依赖顺序的有序列表
    local ordered_targets=($(resolve_build_order "${targets[*]}"))

    echo "使用多设备并发构建模式，设备类型: ${devices[*]}"

    for device in "${devices[@]}"; do
        echo "开始构建 $device 设备类型的镜像"
        if [ "$PARALLEL" = true ]; then
            build_parallel "${ordered_targets[*]}" "$arch" "$device" "$workers"
        else
            for target in "${ordered_targets[@]}"; do
                build_single_image "$target" "$arch" "$device"
            done
        fi
    done
}

# 主流程
main() {
    # 准备构建目标
    build_targets=($(prepare_build_targets "${TARGETS[@]}"))

    # 解析为按依赖顺序的有序列表
    ordered_build_targets=($(resolve_build_order "${build_targets[*]}"))

    echo "构建目标: ${build_targets[*]}"
    echo "依赖顺序: ${ordered_build_targets[*]}"

    # 确定设备列表
    if [ "$DEVICE" = "all" ]; then
        devices=('a2' 'a3')
    else
        devices=($DEVICE)
    fi

    # 执行构建
    if [ "$DEVICE" = "all" ] && [ "$PARALLEL" = true ]; then
        build_multi_device "${ordered_build_targets[*]}" "$ARCH" "${devices[*]}" "$WORKERS"
    else
        for device in "${devices[@]}"; do
            echo "开始构建 $device 设备类型的镜像"
            if [ "$PARALLEL" = true ]; then
                build_parallel "${ordered_build_targets[*]}" "$ARCH" "$device" "$WORKERS"
            else
                for target in "${ordered_build_targets[@]}"; do
                    build_single_image "$target" "$ARCH" "$device"
                done
            fi
        done
    fi
}

# 检查jq是否安装
if ! command -v jq &> /dev/null; then
    echo "错误: jq 命令未安装，请先安装 jq"
    echo "Ubuntu/Debian: sudo apt install jq"
    echo "CentOS/RHEL: sudo yum install jq"
    exit 1
fi

# 检查docker是否安装
if ! command -v docker &> /dev/null; then
    echo "错误: docker 命令未安装，请先安装 docker"
    exit 1
fi

# 检查docker buildx是否安装
if ! docker buildx version &> /dev/null; then
    echo "错误: docker buildx 未安装，请先安装 docker buildx"
    exit 1
fi

# 执行主流程
main