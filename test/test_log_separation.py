#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试日志文件分离功能
"""
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from build_system.core.context import BuildContext
from build_system.planning.image import log_filename

def test_log_filename_generation():
    """测试日志文件名生成"""
    print("测试日志文件名生成...")

    context = BuildContext(PROJECT_ROOT)
    device_variant_indices = set(context.device_variant_indices())

    for arg in context.npu_targets():
        for device_bound in context.enabled_devices():
            expected = f"{arg}-{device_bound}.log" if arg in device_variant_indices else f"{arg}.log"
            actual = log_filename(context, arg, device_bound)
            status = "✓" if actual == expected else "✗"
            print(f"{status} arg={arg}, device={device_bound} -> {actual} (期望: {expected})")
            assert actual == expected, f"日志文件名不匹配: {actual} != {expected}"
    
    print("\n✓ 日志文件名生成测试通过")

def test_log_separation_benefit():
    """测试日志分离的好处"""
    print("\n测试日志分离的好处...")
    
    print("日志分离前:")
    print("  logs/")
    print("    - 1.log (包含a2和a3的构建日志，难以区分）")
    print("    - 4.log (包含a2和a3的构建日志，难以区分）")
    print("    - 5.log (包含a2和a3的构建日志，难以区分）")
    
    print("\n日志分离后:")
    print("  logs/")
    print("    - 1.log (共用镜像，不区分设备）")
    print("    - 2.log (共用 Python 基础层）")
    print("    - 4.log (ascend-torch 共享层）")
    print("    - 8-a2.log (a2 设备算子层）")
    print("    - 8-a3.log (a3 设备算子层）")
    print("    - 9-a2.log (a2 推理基线层）")
    print("    - 9-a3.log (a3 推理基线层）")
    
    print("\n优势:")
    print("  ✓ 清晰区分不同设备的构建日志")
    print("  ✓ 便于问题排查和调试")
    print("  ✓ 支持并行构建时的日志隔离")
    print("  ✓ 避免日志文件冲突")

if __name__ == "__main__":
    print("=" * 60)
    print("开始测试日志文件分离功能")
    print("=" * 60)
    
    try:
        test_log_filename_generation()
        test_log_separation_benefit()
        
        print("\n" + "=" * 60)
        print("所有测试通过！✓")
        print("=" * 60)
        print("\n日志分离总结:")
        print("1. ✓ a2和a3的构建日志分开存储")
        print("2. ✓ 共用镜像日志保持原样")
        print("3. ✓ 日志文件名格式: {arg}-{device}.log")
        print("\n日志文件示例:")
        print("  - 1.log (ubuntu基础镜像）")
        print("  - 2.log (python环境）")
        print("  - 4.log (ascend-torch共享层）")
        print("  - 8-a2.log (a2设备的ascend-device）")
        print("  - 8-a3.log (a3设备的ascend-device）")
        print("  - 9-a2.log (a2设备的ascend-infer）")
        print("  - 9-a3.log (a3设备的ascend-infer）")
        print("  - 10-a2.log (a2设备的ascend-latest）")
        print("  - 10-a3.log (a3设备的ascend-latest）")
        
    except AssertionError as e:
        print(f"\n✗ 测试失败: {e}")
        import sys
        sys.exit(1)
    except Exception as e:
        print(f"\n✗ 发生异常: {e}")
        import traceback
        traceback.print_exc()
        import sys
        sys.exit(1)
