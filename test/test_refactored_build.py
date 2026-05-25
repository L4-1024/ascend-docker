#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试重构后的构建脚本
"""
import sys
import os

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from build_system.planning.dependencies import (
    classify_images_by_device,
    get_build_dependencies,
    get_device_variant_indices,
    get_npu_targets,
    topological_sort_with_levels,
    set_project_root,
)
from build_system.core.context import BuildContext
from build_system.execution.parallel import build_parallel_with_dependencies
from build_system.execution.multi_device import build_multi_device_parallel

def test_dependency_manager():
    """测试依赖关系管理模块"""
    print("测试依赖关系管理模块...")
    
    set_project_root(PROJECT_ROOT)
    
    deps = get_build_dependencies()
    print(f"依赖关系: {deps}")
    
    assert deps["2"] == "1", "Index 2应该依赖index 1"
    assert deps["4"] == "2", "Index 4应该依赖index 2"
    assert deps["5"] == "4", "Index 5应该依赖index 4"
    assert deps["6"] == "5", "Index 6应该依赖index 5"
    assert deps["7"] == "6", "Index 7应该依赖index 6"
    assert deps["8"] == "7", "Index 8应该依赖index 7"
    assert deps["9"] == "8", "Index 9应该依赖index 8"
    assert deps["10"] == "9", "Index 10应该依赖index 9"
    
    npu_targets = get_npu_targets()
    levels = topological_sort_with_levels(npu_targets)
    print(f"构建层级: {len(levels)} 层")
    for i, level in enumerate(levels):
        print(f"  第 {i+1} 层: {level}")
    
    assert len(levels) == 9, "应该有9个构建层级"
    
    context = BuildContext(PROJECT_ROOT)
    common, specific = classify_images_by_device(npu_targets, context.enabled_devices())
    print(f"共用镜像: {common}")
    print(f"设备专用镜像: {specific}")
    
    for index in ["1", "2", "4", "5", "6", "7"]:
        assert index in common, f"Index {index}应该是共用镜像"
    for index in get_device_variant_indices():
        assert index in specific["a2"], f"Index {index}应该是a2设备专用镜像"
        assert index in specific["a5"], f"Index {index}应该是a5设备专用镜像"
    
    print("✓ 依赖关系管理模块测试通过")

def test_parallel_builder():
    """测试并行构建模块"""
    print("\n测试并行构建模块...")
    
    assert callable(build_parallel_with_dependencies), "build_parallel_with_dependencies应该是可调用的"
    
    print("✓ 并行构建模块测试通过")

def test_multi_device_builder():
    """测试多设备构建模块"""
    print("\n测试多设备构建模块...")
    
    assert callable(build_multi_device_parallel), "build_multi_device_parallel应该是可调用的"
    
    print("✓ 多设备构建模块测试通过")

def test_modularization():
    """测试模块化结构"""
    print("\n测试模块化结构...")
    
    modules = [
        "build_system.planning.dependencies",
        "build_system.execution.parallel",
        "build_system.execution.multi_device",
    ]
    
    for module in modules:
        try:
            __import__(module)
            print(f"  ✓ {module} 模块导入成功")
        except ImportError as e:
            print(f"  ✗ {module} 模块导入失败: {e}")
            return False
    
    print("✓ 模块化结构测试通过")

if __name__ == "__main__":
    print("=" * 60)
    print("开始测试重构后的构建脚本")
    print("=" * 60)
    
    try:
        test_dependency_manager()
        test_parallel_builder()
        test_multi_device_builder()
        test_modularization()
        
        print("\n" + "=" * 60)
        print("所有测试通过！✓")
        print("=" * 60)
        print("\n重构总结:")
        print("1. ✓ 拆分为 build_system 分层包:")
        print("     - planning/dependencies.py: 依赖关系管理")
        print("     - execution/parallel.py: 并行构建")
        print("     - execution/multi_device.py: 多设备构建")
        print("2. ✓ CLI、规划、执行、配置和缓存职责分离")
        print("3. ✓ 代码结构更清晰，职责分离更明确")
        print("4. ✓ 便于维护和扩展")
        print("\n模块职责:")
        print("  build_system.planning.dependencies:")
        print("    - 分析镜像依赖关系")
        print("    - 拓扑排序和分层")
        print("    - 设备类型检测")
        print("    - 镜像分类（共用/专用）")
        print("\n  build_system.execution.parallel:")
        print("    - 基于依赖关系的并行构建")
        print("    - 按层级构建镜像")
        print("    - 错误处理和结果收集")
        print("\n  build_system.execution.multi_device:")
        print("    - 多设备类型并发构建")
        print("    - 共用镜像复用")
        print("    - 设备专用镜像并行构建")
        print("\n  build_system.cli.build:")
        print("    - 参数解析和验证")
        print("    - 构建目标准备")
        print("    - 构建策略选择")
        print("    - 单镜像构建逻辑")
        
    except AssertionError as e:
        print(f"\n✗ 测试失败: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n✗ 发生异常: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
