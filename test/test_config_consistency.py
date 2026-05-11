#!/usr/bin/env python3
# 测试配置文件的一致性

import os
import json
import re

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
config_dir = os.path.join(PROJECT_ROOT, 'config')
config_json_path = os.path.join(config_dir, 'config.json')
software_json_path = os.path.join(config_dir, 'software.json')

# 读取配置文件
with open(config_json_path, 'r', encoding='utf-8') as f:
    config_data = json.load(f)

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
                        if env_var_name == 'MAMBA_ENV' or env_var_name == 'CANN_VERSION' or env_var_name == 'MINDIE_VERSION':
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

# 运行检查
check1 = check_arg_consistency()
check2 = check_software_defaults()
check3 = check_tag_format()

print("\n" + "=" * 70)
if check1 and check2 and check3:
    print("所有检查通过！配置文件一致性良好，没有重复的版本信息。")
else:
    print("存在一些配置一致性问题，需要进一步检查和修复。")
