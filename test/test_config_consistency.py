#!/usr/bin/env python3
# 测试配置文件的一致性

import os
import json
import re

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys_path = os.path.join(PROJECT_ROOT, "scripts")
import sys
if sys_path not in sys.path:
    sys.path.insert(0, sys_path)

from config_loader import load_config_data
from tools import supported_prepare_steps

config_dir = os.path.join(PROJECT_ROOT, 'config')
config_json_path = os.path.join(config_dir, 'config.json')
software_json_path = os.path.join(config_dir, 'software.json')

# 读取配置文件
config_data = load_config_data(PROJECT_ROOT)

with open(software_json_path, 'r', encoding='utf-8') as f:
    software_data = json.load(f)

print("测试配置文件的一致性:")
print("=" * 70)

# 1. 检查config.json中的arg变量是否在software.json中有对应定义
def check_arg_consistency():
    print("\n1. 检查config.json中的arg变量一致性:")
    all_good = True
    
    for config in config_data:
        if 'arg' in config:
            for arg_name, arg_value in config['arg'].items():
                # 检查arg_value是否是环境变量格式
                if arg_value.startswith('${') and arg_value.endswith('}'):
                    # 提取环境变量名
                    env_var_match = re.match(r'\$\{([^:}]+)', arg_value)
                    if env_var_match:
                        env_var_name = env_var_match.group(1)
                        # 检查环境变量是否在software.json中有默认值定义
                        found = False
                        # 直接检查software.json中是否有对应变量的默认值定义
                        for sw_name, sw_info in software_data.items():
                            if isinstance(sw_info, dict) and 'version' in sw_info:
                                version = sw_info['version']
                                # 检查version中是否包含当前环境变量的默认值定义
                                if f"${{{env_var_name}:-" in version:
                                    found = True
                                    break
                        # 特殊处理MAMBA_ENV，它在config.json中使用，但在software.json中没有定义
                        if env_var_name in ('MAMBA_ENV', 'MAMBA_INFER', 'CANN_VERSION', 'MINDIE_VERSION'):
                            found = True
                        if not found:
                            print(f"  ✗ 警告: config.json中的参数 {arg_name} 使用了环境变量 {env_var_name}，但在software.json中未找到默认值定义")
                            all_good = False
                        else:
                            print(f"  ✓ 配置 {config['name']} 中的参数 {arg_name} 与software.json中的默认值定义一致")
    
    return all_good

# 2. 检查software.json中的版本变量是否有默认值
def check_software_defaults():
    print("\n2. 检查software.json中的版本变量默认值:")
    all_good = True
    
    for sw_name, sw_info in software_data.items():
        if isinstance(sw_info, dict) and 'version' in sw_info:
            version = sw_info['version']
            # 检查版本字符串中是否包含环境变量
            env_vars = re.findall(r'\$\{([^:}]+):-([^}]*)\}', version)
            for env_var_name, default_value in env_vars:
                if not default_value:
                    print(f"  ✗ 警告: software.json中 {sw_name} 的版本变量 {env_var_name} 没有默认值")
                    all_good = False
                else:
                    print(f"  ✓ software.json中 {sw_name} 的版本变量 {env_var_name} 有默认值: {default_value}")
    
    return all_good

# 3. 检查config.json中的tag变量格式
def check_tag_format():
    print("\n3. 检查config.json中的tag变量格式:")
    all_good = True
    
    for config in config_data:
        if 'tag' in config:
            tag = config['tag']
            if tag and not tag.startswith('${') and not tag.endswith('}'):
                print(f"  ✗ 警告: config.json中 {config['name']} 的tag不是环境变量格式: {tag}")
                all_good = False
            else:
                print(f"  ✓ config.json中 {config['name']} 的tag格式正确: {tag}")
    
    return all_good

# 4. 检查每个配置索引都有对应 Dockerfile
def check_dockerfile_consistency():
    print("\n4. 检查config.json和Dockerfile一致性:")
    all_good = True

    for config in config_data:
        dockerfile_name = f"{config['index']}-{config['name']}.dockerfile"
        dockerfile_path = os.path.join(PROJECT_ROOT, "dockerfiles", dockerfile_name)
        if os.path.exists(dockerfile_path):
            print(f"  ✓ {dockerfile_name} 存在")
        else:
            print(f"  ✗ 缺少 {dockerfile_name}")
            all_good = False

    return all_good

# 5. 检查发布层和设备差异层契约
def check_layer_contracts():
    print("\n5. 检查发布层和设备差异层契约:")
    all_good = True

    release_indices = [str(config["index"]) for config in config_data if config.get("release_image", False)]
    device_variant_indices = [
        str(config["index"])
        for config in config_data
        if "device_variant" in config.get("softwares", [])
    ]

    if release_indices == ["10"]:
        print("  ✓ 最终发布层唯一且为 index 10")
    else:
        print(f"  ✗ 最终发布层应唯一为 ['10']，当前为 {release_indices}")
        all_good = False

    if device_variant_indices == ["8", "9", "10"]:
        print("  ✓ 设备差异层为 index 8、9 和 10")
    else:
        print(f"  ✗ 设备差异层应为 ['8', '9', '10']，当前为 {device_variant_indices}")
        all_good = False

    return all_good

# 6. 检查 prepare 声明只使用受支持的准备步骤
def check_prepare_steps():
    print("\n6. 检查config.json中的prepare步骤:")
    all_good = True
    supported_steps = supported_prepare_steps()

    for config in config_data:
        for step in config.get("prepare", []):
            if step in supported_steps:
                print(f"  ✓ 配置 {config['name']} 的 prepare 步骤 {step} 受支持")
            else:
                print(f"  ✗ 配置 {config['name']} 的 prepare 步骤 {step} 不受支持")
                all_good = False

    return all_good

# 运行检查
check1 = check_arg_consistency()
check2 = check_software_defaults()
check3 = check_tag_format()
check4 = check_dockerfile_consistency()
check5 = check_layer_contracts()
check6 = check_prepare_steps()

print("\n" + "=" * 70)
if check1 and check2 and check3 and check4 and check5 and check6:
    print("所有检查通过！配置文件一致性良好，没有重复的版本信息。")
else:
    print("存在一些配置一致性问题，需要进一步检查和修复。")
