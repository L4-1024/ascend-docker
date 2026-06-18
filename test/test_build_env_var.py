#!/usr/bin/env python3
# 测试构建脚本中的环境变量解析功能

import os
import sys
import json

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from build_system.core.context import BuildContext
from build_system.planning.image import get_build_args, get_dest_image
from build_system.artifacts.manager import resolve_env_var

print("测试构建脚本中的环境变量解析功能:")
print("=" * 70)

# 测试1: 测试resolve_env_var函数
print("测试1 - resolve_env_var函数:")
test_cases = [
    ('${DOCKER_TAG:-}', ''),
    ('${DOCKER_TAG:-v1.0}', 'v1.0'),
    ('${UBUNTU_VERSION:-24.04}', '24.04'),
    ('${CANN_VERSION:-8.5.1}', '8.5.1'),
    ('swr.cn-north-4.myhuaweicloud.com/ascend-sact/ubuntu${ubuntu_version:-24.04}:${DOCKER_TAG:-}', 
     'swr.cn-north-4.myhuaweicloud.com/ascend-sact/ubuntu24.04:'),
]

for test_str, expected in test_cases:
    result = resolve_env_var(test_str)
    status = "✓" if result == expected else "✗"
    print(f"  {status} {test_str} -> {result} (期望: {expected})")
    assert result == expected, f"测试失败: {test_str} 期望 {expected}，得到 {result}"

# 测试2: 测试get_dest_image函数
print("\n测试2 - get_dest_image函数:")

# 创建测试用的build_params
test_build_params = {
    "index": 1,
    "name": "ubuntu",
    "tag": "${DOCKER_TAG:-}",
    "device_bound": "a2"
}

# 模拟 software 坐标内容
test_software_info = {
    "ubuntu": {"version": "${UBUNTU_VERSION:-24.04}"}
}

import tempfile
import shutil

temp_dir = tempfile.mkdtemp()
try:
    artifacts_dir = os.path.join(temp_dir, "config", "artifacts")
    config_dir = os.path.join(temp_dir, "config")
    layers_dir = os.path.join(config_dir, "layers")
    manifests_dir = os.path.join(temp_dir, "config", "manifests")
    os.makedirs(os.path.join(artifacts_dir, "1-ubuntu"), exist_ok=True)
    os.makedirs(layers_dir, exist_ok=True)
    os.makedirs(manifests_dir, exist_ok=True)
    with open(os.path.join(layers_dir, "common.json"), "w") as f:
        json.dump([{"index": 1, "name": "ubuntu"}], f)
    with open(os.path.join(layers_dir, "gpu.json"), "w") as f:
        json.dump([], f)
    with open(os.path.join(layers_dir, "npu.json"), "w") as f:
        json.dump([], f)
    with open(os.path.join(artifacts_dir, "global-config.json"), "w") as f:
        json.dump({"image_coordinates": {"global_tag": {"version": "${GLOBAL_TAG:-v4.1}"}, **test_software_info}}, f)
    with open(os.path.join(artifacts_dir, "1-ubuntu", "download.json"), "w") as f:
        json.dump({}, f)
    with open(os.path.join(artifacts_dir, "1-ubuntu", "build.json"), "w") as f:
        json.dump({}, f)
    with open(os.path.join(manifests_dir, "architecture.json"), "w") as f:
        json.dump({"architecture_mappings": {}}, f)
    
    # 测试get_dest_image
    context = BuildContext(temp_dir, strict_config=False)
    dest_image = get_dest_image(context, test_build_params, "${DOCKER_TAG:-}")
    print(f"  测试结果: {dest_image}")
    # 验证结果不包含未解析的环境变量
    assert '${' not in dest_image, f"测试失败: 结果中仍包含未解析的环境变量: {dest_image}"
    assert '}' not in dest_image, f"测试失败: 结果中仍包含未解析的环境变量: {dest_image}"
    print("  ✓ 测试通过")
finally:
    # 清理临时目录
    shutil.rmtree(temp_dir)

# 测试3: 测试get_build_args函数
print("\n测试3 - get_build_args函数:")

test_key_value = {
    "CANN_VERSION": "${CANN_VERSION:-8.5.1}",
    "MAMBA_ENV": "${MAMBA_ENV:-ascend-torch}"
}

context = BuildContext(PROJECT_ROOT)
build_args = get_build_args(context, test_key_value)
print(f"  测试结果: {build_args}")
# 验证结果不包含未解析的环境变量
for arg in build_args:
    if "=" in arg:
        value = arg.split("=", 1)[1]
        assert '${' not in value, f"测试失败: 结果中仍包含未解析的环境变量: {value}"
        assert '}' not in value, f"测试失败: 结果中仍包含未解析的环境变量: {value}"
print("  ✓ 测试通过")

print("\n" + "=" * 70)
print("所有测试通过！构建脚本中的环境变量解析功能正常工作。")
print("修复成功：环境变量现在可以在镜像名称中正确解析，不会出现 'invalid reference format' 错误。")
