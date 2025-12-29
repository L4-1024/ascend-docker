#!/bin/bash

# 从输入参数中解析键值对
parse_command_line_args "$@"

model_path=${MODEL_PATH}
output_file=${OUTPUT_FILE}

sglang generate --model-path ${model_path} \
    --text-encoder-cpu-offload=false --image-encoder-cpu-offload=false --pin-cpu-memory \
    --prompt "a curious raccoon peers through a vibrant field of yellow sunflowers, its eyes wide with interest." \
    --output-path ${output_file} \
    --save-output