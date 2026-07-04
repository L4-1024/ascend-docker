#!/usr/bin/env bash
set -euxo pipefail

cd "${SOURCE_DIR}"
sed -i 's/pandas==2.0.3/pandas==2.3.2/g' pyproject.toml
sed -i 's/"numpy"/"numpy==2.4.4"/g' pyproject.toml
git clone --depth 1 --branch core_v0.12.1 https://gitcode.com/GitHub_Trending/me/Megatron-LM.git
cp -r ./Megatron-LM/megatron ./
rm -rf Megatron-LM
python -m build --wheel --no-isolation --outdir "${OUT_DIR}"
