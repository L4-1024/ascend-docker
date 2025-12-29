BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

WAN2_2_TESTCASE_PATH=$BASE_DIR
WAN2_2_DIFFUSERS_CHECKPOINT=$WAN2_2_TESTCASE_PATH/Wan2.2-TI2V-5B-Diffusers
WAN2_2_MM_CONVERT_PATH=$WAN2_2_TESTCASE_PATH/Wan2.2-TI2V-5B-Diffusers/mm_convert

MINDSPEED_MM_PATH=/usr/local/Ascend/MindSpeed-MM/

NPUS_PER_NODE=$(npu-smi info -l | awk '/Total Count/{print $NF}')
MASTER_ADDR=${MASTER_ADDR:-${PET_MASTER_ADDR:-"127.0.0.1"}}
MASTER_PORT=${MASTER_PORT:-${PET_MASTER_PORT:-29500}}
NNODES=${NNODES:-${PET_NNODES:-1}}
NODE_RANK=${NODE_RANK:-${PET_NODE_RANK:-0}}
WORLD_SIZE=$((NNODES * NPUS_PER_NODE))

sed -i "s|{place_holder}|$WAN2_2_TESTCASE_PATH|g" $WAN2_2_TESTCASE_PATH/config/data.json
sed -i "s|{place_holder}|$WAN2_2_TESTCASE_PATH|g" $WAN2_2_TESTCASE_PATH/config/data.txt
sed -i "s|sharding_size: 8|sharding_size: $WORLD_SIZE|g" /usr/local/Ascend/MindSpeed-MM/examples/wan2.2/fsdp2_config.yaml 

echo "@###################################################"
cat /usr/local/Ascend/MindSpeed-MM/examples/wan2.2/fsdp2_config.yaml 

rm -rf /usr/local/Ascend/MindSpeed-MM/Wan2.2-TI2V-5B-Diffusers
# 仅当目标软链接不存在时才创建
if [ ! -e /usr/local/Ascend/MindSpeed-MM/Wan2.2-TI2V-5B-Diffusers ]; then
    ln -s $WAN2_2_DIFFUSERS_CHECKPOINT /usr/local/Ascend/MindSpeed-MM/Wan2.2-TI2V-5B-Diffusers
fi
if [ ! -e /usr/local/Ascend/MindSpeed-MM/Wan2.2-TI2V-5B-Diffusers/mm_convert ]; then
    ln -s $WAN2_2_MM_CONVERT_PATH /usr/local/Ascend/MindSpeed-MM/Wan2.2-TI2V-5B-Diffusers/mm_convert
fi  

output_dir="${WAN2_2_TESTCASE_PATH}/output" && mkdir -p "$output_dir"

cd $MINDSPEED_MM_PATH

# 该变量只用于规避megatron对其校验，对npu无效
export CUDA_DEVICE_MAX_CONNECTIONS=2 # 开启FSDP2时，不能置为1
export ASCEND_SLOG_PRINT_TO_STDOUT=0
export ASCEND_GLOBAL_LOG_LEVEL=3
export TASK_QUEUE_ENABLE=1
export COMBINED_ENABLE=1
export CPU_AFFINITY_CONF=1
export HCCL_CONNECT_TIMEOUT=1200
export PYTORCH_NPU_ALLOC_CONF=expandable_segments:True
export HCCL_INTRA_ROCE_ENABLE=1

echo "#######################################Environment variables:"
echo "PET_NPROC_PER_NODE: ${NPUS_PER_NODE}"
echo "PET_NNODES: ${NNODES}"
echo "PET_NODE_RANK: ${NODE_RANK}"
echo "PET_MASTER_ADDR: ${MASTER_ADDR}"
echo "PET_MASTER_PORT: ${MASTER_PORT}"
echo "Total world size: ${WORLD_SIZE}"

TP=1
PP=1
VP=1
CP=1
MBS=1
GRAD_ACC_STEP=1
DP=$(($WORLD_SIZE/$TP/$PP/$CP))
GBS=$(($MBS*$GRAD_ACC_STEP*$DP))

MM_DATA="$WAN2_2_TESTCASE_PATH/config/data.json"
MM_MODEL="$WAN2_2_TESTCASE_PATH/config/pretrain_model.json"
MM_TOOL="$MINDSPEED_MM_PATH/mindspeed_mm/tools/tools.json"
LOAD_PATH="Wan2.2-TI2V-5B-Diffusers/mm_convert"  # ensure the wandit weight be converted
SAVE_PATH=$output_dir
fsdp2_config="$MINDSPEED_MM_PATH/examples/wan2.2/fsdp2_config.yaml"

DISTRIBUTED_ARGS="
    --nproc_per_node $NPUS_PER_NODE \
    --nnodes $NNODES \
    --node_rank $NODE_RANK \
    --master_addr $MASTER_ADDR \
    --master_port $MASTER_PORT
"

GPT_ARGS="
    --tensor-model-parallel-size ${TP} \
    --pipeline-model-parallel-size ${PP} \
    --virtual-pipeline-model-parallel-size ${VP} \
    --context-parallel-size ${CP} \
    --context-parallel-algo ulysses_cp_algo \
    --micro-batch-size ${MBS} \
    --global-batch-size ${GBS} \
    --num-workers 8 \
    --lr 1e-5 \
    --min-lr 1e-5 \
    --adam-beta1 0.9 \
    --adam-beta2 0.999 \
    --adam-eps 1e-8 \
    --lr-decay-style constant \
    --weight-decay 1e-2 \
    --lr-warmup-init 0 \
    --lr-warmup-iters 0 \
    --clip-grad 1.0 \
    --train-iters 10 \
    --no-gradient-accumulation-fusion \
    --no-load-optim \
    --no-load-rng \
    --no-save-optim \
    --no-save-rng \
    --bf16 \
    --use-fused-rmsnorm \
    --use-torch-fsdp2 \
    --fsdp2-config-path ${fsdp2_config} \
    --optimizer-selection fused_torch_adamw \
    --untie-embeddings-and-output-weights \
"

MM_ARGS="
    --mm-data $MM_DATA \
    --mm-model $MM_MODEL \
    --mm-tool $MM_TOOL
"

OUTPUT_ARGS="
    --log-interval 1 \
    --save-interval 10000 \
    --eval-interval 10000 \
    --eval-iters 10 \
    --load $LOAD_PATH \
    --save $SAVE_PATH \
    --ckpt-format torch_dcp \
"

logfile=$(date +%Y%m%d)_$(date +%H%M%S)
mkdir -p logs
torchrun $DISTRIBUTED_ARGS pretrain_sora.py \
    $GPT_ARGS \
    $MM_ARGS \
    $OUTPUT_ARGS \
    --distributed-backend nccl \
    2>&1 | tee logs/train_${logfile}.log

chmod 440 logs/train_${logfile}.log
find $SAVE_PATH -type d -exec chmod 750 {} \;
find $SAVE_PATH -type f -exec chmod 640 {} \;
STEP_TIME=`grep "elapsed time per iteration" logs/train_${logfile}.log | awk -F ':' '{print$5}' | awk -F '|' '{print$1}' | head -n 200 | tail -n 100 | awk '{sum+=$1} END {if (NR != 0) printf("%.1f",sum/NR)}'`
SPS=`awk 'BEGIN{printf "%.3f\n", '${GBS}'*1000/'${STEP_TIME}'}'`
echo "Elapsed Time Per iteration: $STEP_TIME, Average Samples per Second: $SPS"

