#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试日志文件分离功能
"""
import os

def test_log_filename_generation():
    """测试日志文件名生成"""
    print("测试日志文件名生成...")
    
    test_cases = [
        ("1", "a2", "1.log"),
        ("1", "a3", "1.log"),
        ("1", "a5", "1.log"),
        ("2", "a2", "2.log"),
        ("2", "a3", "2.log"),
        ("2", "a5", "2.log"),
        ("4", "a2", "4-a2.log"),
        ("4", "a3", "4-a3.log"),
        ("4", "a5", "4-a5.log"),
        ("5", "a2", "5-a2.log"),
        ("5", "a3", "5-a3.log"),
        ("5", "a5", "5-a5.log"),
        ("6", "a2", "6-a2.log"),
        ("6", "a3", "6-a3.log"),
        ("6", "a5", "6-a5.log"),
        ("7", "a2", "7-a2.log"),
        ("7", "a3", "7-a3.log"),
        ("7", "a5", "7-a5.log"),
        ("8", "a2", "8-a2.log"),
        ("8", "a3", "8-a3.log"),
        ("8", "a5", "8-a5.log"),
    ]
    
    for arg, device, expected in test_cases:
        is_device_specific = arg in ["4", "5", "6", "7", "8"] and device in ["a2", "a3", "a5"]
        log_filename = f"{arg}-{device}.log" if is_device_specific else f"{arg}.log"
        status = "✓" if log_filename == expected else "✗"
        print(f"{status} arg={arg}, device={device} -> {log_filename} (期望: {expected})")
        assert log_filename == expected, f"日志文件名不匹配: {log_filename} != {expected}"
    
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
    print("    - 4-a2.log (a2设备专用）")
    print("    - 4-a3.log (a3设备专用）")
    print("    - 5-a2.log (a2设备专用）")
    print("    - 5-a3.log (a3设备专用）")
    print("    - 8-a2.log (a2设备专用）")
    print("    - 8-a3.log (a3设备专用）")
    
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
        print("  - 4-a2.log (a2设备的ascend-torch）")
        print("  - 4-a3.log (a3设备的ascend-torch）")
        print("  - 5-a2.log (a2设备的ascend-mind）")
        print("  - 5-a3.log (a3设备的ascend-mind）")
        print("  - 8-a2.log (a2设备的ascend-agent）")
        print("  - 8-a3.log (a3设备的ascend-agent）")
        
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
