#!/bin/bash
BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

export PATH=/root/anaconda3/envs/ascend/bin:$PATH
export GLOO_SOCKET_IFNAME=${NIC:-enp91s0np0}  ### 启智平台配置问题
export NCCL_SOCKET_IFNAME=${NIC:-enp91s0np0} 

. /usr/local/Ascend/ascend-toolkit/set_env.sh
. /usr/local/Ascend/nnal/atb/set_env.sh
export LD_LIBRARY_PATH=/usr/local/Ascend/nnae/latest/lib64:$LD_LIBRARY_PATH
export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH
export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH

bash $BASE_DIR/wan2.2-5B-training-testcase.sh