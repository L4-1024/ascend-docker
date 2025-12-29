# 从输入参数中解析键值对
parse_command_line_args "$@"

model_path=${MODEL_PATH}
output_file=${OUTPUT_FILE}

export ALGO=0
export PYTORCH_NPU_ALLOC_CONF='expandable_segments:True'
export TASK_QUEUE_ENABLE=2
export CPU_AFFINITY_CONF=1
export TOKENIZERS_PARALLELISM=false
export HCCL_INTRA_ROCE_ENABLE=1

torchrun --nproc_per_node=8 --master_port=23459 /usr/local/Ascend/thirdparty/Wan2.2/generate.py \
  --task t2v-A14B \
  --ckpt_dir ${model_path} \
  --size 1280*720 \
  --frame_num 81 \
  --sample_steps 40 \
  --t5_fsdp \
  --dit_fsdp \
  --offload_model False \
  --cfg_size 1 \
  --ulysses_size 8 \
  --prompt "Two anthropomorphic cats in comfy boxing gear and bright gloves fight intensely on a spotlighted stage." \
  --base_seed 0
  --save_file "$output_file"
 