#!/bin/bash
parse_command_line_args() {
    # -------------------------- 1. 定义默认参数（用户可修改）---------------------------
    local _model_path=""          # 
    local _output_file=""      # 

    # -------------------------- 2. 定义短选项/长选项（用户可修改）-----------------------
    # 短选项：冒号表示选项后需跟参数（如m:表示-m需要参数）
    local shortopts="m:o:"
    # 长选项：等号表示选项后需跟参数（如model_path=表示--model_path需要参数）
    local longopts="model_path:,output_file:"

    # -------------------------- 3. 用getopt解析参数（兼容长选项）------------------------
    # 格式化参数，将解析后的参数存入temp变量
    local temp
    temp=$(getopt -o "$shortopts" --long "$longopts" -- "$@")
    # 如果解析失败，退出脚本
    if [ $? -ne 0 ]; then
        echo "错误：无效的命令行参数！" >&2
        exit 1
    fi

    # 替换原命令行参数为解析后的参数
    eval set -- "$temp"

    # -------------------------- 4. 遍历解析后的参数（核心逻辑）--------------------------
    while true; do
        case "$1" in
            # 无参数选项：帮助
            -m|--model_path)
                _model_path="$2"
                shift 2
                ;;
            # 带参数选项：用户名
            -o|--output_file)
                _output_file="$2"
                shift 2
                ;;
            --)
                shift
                break
                ;;
            # 未知选项（理论上不会触发，因getopt已提前校验）
            *)
                echo "错误：未知的选项 $1！" >&2
                exit 1
                ;;
        esac
    done

    # -------------------------- 5. 暴露解析后的参数（全局变量，供外部使用）----------------
    # 注意：全局变量名建议大写，避免与局部变量冲突
    MODEL_PATH="$_model_path"
    OUTPUT_FILE="$_output_file"

    # -------------------------- 6. 处理剩余的非选项参数（可选）---------------------------
    # 如果有未解析的非选项参数，存入全局变量EXTRA_ARGS
    EXTRA_ARGS="$@"
}

export -f parse_command_line_args