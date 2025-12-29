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
--task ti2v-5B \
--ckpt_dir ${model_path} \
--size 1280*704 \
--frame_num 81 \
--sample_steps 50 \
--t5_fsdp \
--dit_fsdp \
--offload_model False \
--base_seed 0 \
--cfg_size 1 \
--ulysses_size 8 \
--use_attentioncache \
--start_step 20 \
--attentioncache_ratio 1.2 \
--attentioncache_interval 2 \
--end_step 47 \
--image /usr/local/Ascend/thirdparty/Wan2.2/examples/i2v_input.JPG \
--prompt "Summer beach vacation style, a white cat wearing sunglasses sits on a surfboard. The fluffy-furred feline gazes directly at the camera with a relaxed expression. Blurred beach scenery forms the background featuring crystal-clear waters, distant green hills, and a blue sky dotted with white clouds. The cat assumes a naturally relaxed posture, as if savoring the sea breeze and warm sunlight. A close-up shot highlights the feline's intricate details and the refreshing atmosphere of the seaside." \
--save_file ${output_file}
