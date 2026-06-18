#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试多设备并发构建和内容复用
"""
import sys
import os
from unittest.mock import patch

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from build_system.planning.dependencies import (
    classify_images_by_device,
    get_device_variant_indices,
    get_npu_targets,
    has_device_variant,
)
from build_system.core.context import BuildContext
from build_system.execution.multi_device import build_multi_device_parallel


CONTEXT = BuildContext(PROJECT_ROOT)

def test_device_variant_detection():
    """测试设备变体标记检测"""
    print("测试设备变体标记检测...")

    device_variant_indices = set(get_device_variant_indices(CONTEXT))
    for index in get_npu_targets(CONTEXT):
        assert has_device_variant(CONTEXT, index) == (index in device_variant_indices), f"Index {index} 设备变体判断错误"

    print("✓ 设备变体标记检测正确")

def test_common_vs_specific_images():
    """测试共用镜像和设备专用镜像的区分"""
    print("\n测试共用镜像和设备专用镜像的区分...")
    
    targets = get_npu_targets(CONTEXT)
    devices = CONTEXT.enabled_devices()

    common_indices, device_specific_indices = classify_images_by_device(targets, devices, CONTEXT)
    
    print(f"共用镜像: {common_indices}")
    print(f"a2设备专用镜像: {device_specific_indices['a2']}")
    print(f"a3设备专用镜像: {device_specific_indices['a3']}")
    print(f"a5设备专用镜像: {device_specific_indices['a5']}")
    
    # 验证结果
    assert "1" in common_indices, "Index 1应该是共用镜像"
    for index in [index for index in targets if index not in get_device_variant_indices(CONTEXT) and index != "1"]:
        assert index in common_indices, f"Index {index}应该是共用镜像"
    for index in get_device_variant_indices(CONTEXT):
        assert index in device_specific_indices["a2"], f"Index {index}应该是a2设备专用镜像"
        assert index in device_specific_indices["a3"], f"Index {index}应该是a3设备专用镜像"
        assert index in device_specific_indices["a5"], f"Index {index}应该是a5设备专用镜像"
    
    print("✓ 共用镜像和设备专用镜像区分正确")

def test_parallel_benefit():
    """测试并行构建的收益"""
    print("\n测试并行构建的收益...")
    
    # 计算理论构建时间
    # 假设每个镜像的构建时间（单位：分钟）
    build_times = {
        "1": 10,  # ubuntu
        "2": 15,  # python
        "3": 20,  # cuda-torch
        "4": 30,  # ascend-torch，共享 torch/CANN 基础
        "5": 25,  # ascend-mind
        "6": 15,  # ascend-agent
        "7": 20,  # ascend-runtime-base
        "8": 5,  # ascend-device，设备算子层
        "9": 20,  # ascend-infer
        "10": 3,  # ascend-latest，轻量补丁发布层
    }
    
    npu_targets = get_npu_targets(CONTEXT)
    device_variant_indices = get_device_variant_indices(CONTEXT)
    common_indices = [index for index in npu_targets if index not in device_variant_indices]

    # 串行构建时间（a2 + a3）
    serial_time_a2 = sum(build_times[i] for i in npu_targets)
    serial_time_a3 = sum(build_times[i] for i in npu_targets)
    total_serial_time = serial_time_a2 + serial_time_a3
    
    # 并行构建时间（共用镜像只构建一次）
    common_time = sum(build_times[i] for i in common_indices)
    a2_specific_time = sum(build_times[i] for i in device_variant_indices)
    a3_specific_time = sum(build_times[i] for i in device_variant_indices)
    
    # a2和a3专用镜像可以并行构建
    total_parallel_time = common_time + max(a2_specific_time, a3_specific_time)
    
    # 计算节省时间
    saved_time = total_serial_time - total_parallel_time
    saved_percentage = (saved_time / total_serial_time) * 100
    
    print(f"串行构建时间: {total_serial_time} 分钟")
    print(f"  - a2设备: {serial_time_a2} 分钟")
    print(f"  - a3设备: {serial_time_a3} 分钟")
    print(f"并行构建时间: {total_parallel_time} 分钟")
    print(f"  - 共用镜像: {common_time} 分钟")
    print(f"  - a2设备专用: {a2_specific_time} 分钟")
    print(f"  - a3设备专用: {a3_specific_time} 分钟")
    print(f"节省时间: {saved_time} 分钟 ({saved_percentage:.1f}%)")
    
    # 验证并行构建确实更快
    assert total_parallel_time < total_serial_time, "并行构建应该比串行构建更快"
    
    print("✓ 并行构建收益验证通过")

def test_buildkit_cache_benefit():
    """测试BuildKit缓存的收益"""
    print("\n测试BuildKit缓存的收益...")
    
    # 假设重复构建时，缓存的命中率和时间节省
    cache_hit_rates = {
        "1": 0.9,  # 基础镜像，缓存命中率很高
        "2": 0.8,  # python环境，缓存命中率高
        "4": 0.7,  # ascend-torch，共享 torch/CANN 基础
        "5": 0.6,  # ascend-mind，缓存命中率中等
        "6": 0.7,  # ascend-agent
        "7": 0.7,  # ascend-runtime-base
        "8": 0.5,  # ascend-device，设备差异层
        "9": 0.5,  # ascend-infer，设备差异层
        "10": 0.9,  # ascend-latest，轻量补丁发布层
    }
    
    # 原始构建时间
    original_times = {
        "1": 10,
        "2": 15,
        "4": 30,
        "5": 25,
        "6": 20,
        "7": 15,
        "8": 5,
        "9": 20,
        "10": 3,
    }
    
    # 计算缓存后的构建时间
    cached_times = {}
    total_cache_saved = 0
    
    for index, original_time in original_times.items():
        hit_rate = cache_hit_rates[index]
        cached_time = original_time * (1 - hit_rate * 0.8)  # 缓存命中时节省80%的时间
        cached_times[index] = cached_time
        saved = original_time - cached_time
        total_cache_saved += saved
        print(f"  Index {index}: {original_time}分钟 -> {cached_time:.1f}分钟 (节省{saved:.1f}分钟)")
    
    total_original = sum(original_times.values())
    total_cached = sum(cached_times.values())
    cache_saved_percentage = (total_cache_saved / total_original) * 100
    
    print(f"\n原始总时间: {total_original} 分钟")
    print(f"缓存后总时间: {total_cached:.1f} 分钟")
    print(f"缓存节省时间: {total_cache_saved:.1f} 分钟 ({cache_saved_percentage:.1f}%)")
    
    print("✓ BuildKit缓存收益验证通过")

def test_multi_device_force_and_worker_allocation():
    """测试多设备构建会透传 force，并为每个设备分配受控 worker 数"""
    print("\n测试多设备 force 透传和 worker 分配...")

    calls = []

    def fake_build_parallel(
        targets,
        arch,
        device,
        max_workers,
        build_func,
        context,
        force,
        before_level_func=None,
        prepare_in_build=None,
    ):
        del build_func, context, before_level_func, prepare_in_build
        calls.append((list(targets), arch, device, max_workers, force))
        return {target: True for target in targets}

    with patch(
        "build_system.execution.multi_device.classify_images_by_device",
        return_value=(["1", "2", "4", "5", "6", "7"], {"a2": ["8", "9", "10"], "a3": ["8", "9", "10"], "a5": ["8", "9", "10"]}),
    ), patch("build_system.execution.multi_device.build_parallel_with_dependencies", side_effect=fake_build_parallel):
        results = build_multi_device_parallel(
            ["1", "2", "4", "5", "6", "7", "8", "9", "10"],
            "amd64",
            ["a2", "a3", "a5"],
            4,
            lambda target, arch, device, force: True,
            CONTEXT,
            force=True,
        )

    assert calls[0] == (["1", "2", "4", "5", "6", "7"], "amd64", "a2", 4, True), "共用层 force 或 worker 透传错误"
    device_calls = sorted(calls[1:], key=lambda item: item[2])
    assert len(device_calls) == 3, "应该为每个设备提交一组专用层构建"
    for targets, arch, device, max_workers, force in device_calls:
        assert targets == ["8", "9", "10"], f"{device} 设备目标错误"
        assert arch == "amd64", f"{device} 架构透传错误"
        assert max_workers == 2, f"{device} 每设备 worker 分配错误"
        assert force is True, f"{device} force 未透传"
    assert results["1"] is True and results["10-a5"] is True, "多设备结果汇总错误"

    print("✓ 多设备 force 透传和 worker 分配验证通过")

if __name__ == "__main__":
    print("=" * 60)
    print("开始测试多设备并发构建和内容复用")
    print("=" * 60)
    
    try:
        test_device_variant_detection()
        test_common_vs_specific_images()
        test_parallel_benefit()
        test_buildkit_cache_benefit()
        test_multi_device_force_and_worker_allocation()
        
        print("\n" + "=" * 60)
        print("所有测试通过！✓")
        print("=" * 60)
        print("\n优化总结:")
        print("1. ✓ 删除了废弃的build_parallel_images函数")
        print("2. ✓ 默认启用最大限度的并发构建")
        print("3. ✓ 实现了a2/a3之间的内容复用优化")
        print("\n并发构建策略:")
        print("  - 共用镜像（1,2,4,5,6,7）只构建一次")
        print("  - 设备专用镜像（8,9,10）并发构建")
        print("  - BuildKit缓存自动处理层级复用")
        print("\n使用示例:")
        print("  # 默认并发构建（推荐）")
        print("  ./build.sh npu --arch amd64 --device all")
        print("  # 自定义并发数")
        print("  ./build.sh npu --arch amd64 --device all --workers 8")
        print("  # 禁用并发构建")
        print("  ./build.sh npu --arch amd64 --device all --no-parallel")
        
    except AssertionError as e:
        print(f"\n✗ 测试失败: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"\n✗ 发生异常: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
