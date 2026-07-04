#!/usr/bin/env bash
# software: cann_common
# 配置 CANN 运行时环境变量和安装信息
set -euo pipefail

CANN_VERSION="${CANN_VERSION:?CANN_VERSION is required}"

echo "Install_Path=/usr/local/Ascend" > /etc/Ascend/ascend_cann_install.info && \
    INFO=Toolkit_InstallPath=/usr/local/Ascend/cann-${CANN_VERSION} && \
    echo ${INFO} >> /etc/Ascend/ascend_cann_install.info && \
    echo 'export LD_LIBRARY_PATH=/usr/local/Ascend/driver/:$LD_LIBRARY_PATH' >> ~/.bashrc && \
    echo 'export LD_LIBRARY_PATH=/usr/local/Ascend/driver/lib64/driver/:$LD_LIBRARY_PATH' >> ~/.bashrc && \
    echo 'source /usr/local/Ascend/ascend-toolkit/set_env.sh' >> ~/.bashrc && \
    echo 'source /usr/local/Ascend/nnal/atb/set_env.sh' >> ~/.bashrc