#!/usr/bin/env python3
# 测试环境变量解析功能

import os
import re

def resolve_env_var(value):
    """解析环境变量"""
    pattern = r'\$\{([^:}]+)(?::-(.*?))?\}'
    def replace_var(match):
        var_name = match.group(1)
        default_value = match.group(2) if match.group(2) else ''
        return os.environ.get(var_name, default_value)
    return re.sub(pattern, replace_var, value)

# 测试用例
print("测试环境变量解析功能:")
print("=" * 50)

# 测试1: 基本环境变量
os.environ['TEST_VAR'] = 'test_value'
test_str1 = '${TEST_VAR}'
result1 = resolve_env_var(test_str1)
print(f"测试1 - 基本环境变量: {test_str1} -> {result1}")
assert result1 == 'test_value', f"测试1失败: 期望 'test_value'，得到 '{result1}'"

# 测试2: 带默认值的环境变量
os.environ.pop('NON_EXISTENT_VAR', None)  # 确保变量不存在
test_str2 = '${NON_EXISTENT_VAR:-default_value}'
result2 = resolve_env_var(test_str2)
print(f"测试2 - 带默认值的环境变量: {test_str2} -> {result2}")
assert result2 == 'default_value', f"测试2失败: 期望 'default_value'，得到 '{result2}'"

# 测试3: 空默认值的环境变量
os.environ.pop('EMPTY_DEFAULT_VAR', None)  # 确保变量不存在
test_str3 = '${EMPTY_DEFAULT_VAR:-}'
result3 = resolve_env_var(test_str3)
print(f"测试3 - 空默认值的环境变量: {test_str3} -> '{result3}'")
assert result3 == '', f"测试3失败: 期望空字符串，得到 '{result3}'"

# 测试4: 嵌套环境变量（不支持，但应该能正常处理）
os.environ['PARENT_VAR'] = 'parent'
test_str4 = '${PARENT_VAR}_suffix'
result4 = resolve_env_var(test_str4)
print(f"测试4 - 环境变量后缀: {test_str4} -> {result4}")
assert result4 == 'parent_suffix', f"测试4失败: 期望 'parent_suffix'，得到 '{result4}'"

# 测试5: 复杂字符串中的环境变量
test_str5 = 'prefix-${TEST_VAR}-${NON_EXISTENT_VAR:-default}-suffix'
result5 = resolve_env_var(test_str5)
print(f"测试5 - 复杂字符串中的环境变量: {test_str5} -> {result5}")
assert result5 == 'prefix-test_value-default-suffix', f"测试5失败: 期望 'prefix-test_value-default-suffix'，得到 '{result5}'"

# 测试6: 模拟原始错误场景中的镜像名称
test_str6 = 'swr.cn-north-4.myhuaweicloud.com/ascend-sact/ubuntu${ubuntu_version:-24.04}:${DOCKER_TAG:-}'
result6 = resolve_env_var(test_str6)
print(f"测试6 - 原始错误场景: {test_str6} -> {result6}")
# 验证结果不包含未解析的环境变量
assert '${' not in result6, f"测试6失败: 结果中仍包含未解析的环境变量: {result6}"
assert '}' not in result6, f"测试6失败: 结果中仍包含未解析的环境变量: {result6}"

print("=" * 50)
print("所有测试通过！环境变量解析功能正常工作。")
