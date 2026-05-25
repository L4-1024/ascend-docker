#!/usr/bin/env python3
import sys
import os

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from build_system.core.context import BuildContext

CONTEXT = BuildContext(PROJECT_ROOT)

def simulate_build(targets, device):
    """模拟构建过程，返回构建顺序"""
    devices = [device] if device_bound != "all" else CONTEXT.enabled_devices()
    build_plan = []
    primary_device = CONTEXT.enabled_devices()[0]
    
    for dev in devices:
        print(f"\n设备类型: {dev}")
        for arg in targets:
            if arg == "npu":
                for index in CONTEXT.npu_targets():
                    if device_bound == "all" and not CONTEXT.has_device_variant(index) and dev != primary_device:
                        print(f"  跳过 {index}，因为不涉及设备类型差异，已在 {primary_device} 中构建")
                        continue
                    print(f"  构建镜像 {index} ({dev})")
                    build_plan.append((index, dev))
            else:
                if device_bound == "all" and not CONTEXT.has_device_variant(arg) and dev != primary_device:
                    print(f"  跳过 {arg}，因为不涉及设备类型差异，已在 {primary_device} 中构建")
                    continue
                print(f"  构建镜像 {arg} ({dev})")
                build_plan.append((arg, dev))
    
    return build_plan

if __name__ == "__main__":
    print("=" * 60)
    print("验证 ./build.sh npu 构建逻辑")
    print("=" * 60)
    
    print("\n检查哪些 index 涉及 device_variant:")
    for index in CONTEXT.npu_targets():
        result = CONTEXT.has_device_variant(index)
        print(f"  Index {index}: {result}")
    
    print("\n" + "=" * 60)
    print("模拟构建过程: ./build.sh npu")
    print("=" * 60)
    
    build_plan = simulate_build(["npu"], "all")
    
    print("\n" + "=" * 60)
    print("构建计划汇总:")
    print("=" * 60)
    for i, (index, dev) in enumerate(build_plan, 1):
        print(f"{i}. 镜像 {index} ({dev})")
    
    print(f"\n总计: {len(build_plan)} 个镜像")
    print(f"  - a2 设备: {sum(1 for _, dev in build_plan if dev == 'a2')} 个")
    print(f"  - a3 设备: {sum(1 for _, dev in build_plan if dev == 'a3')} 个")
    print(f"  - a5 设备: {sum(1 for _, dev in build_plan if dev == 'a5')} 个")
