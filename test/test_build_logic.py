#!/usr/bin/env python3
import sys
import os
import json

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)

def has_device_place(index):
    """检查指定index的配置是否包含device_place"""
    if index == "test":
        return False
    try:
        config_path = os.path.join(PROJECT_ROOT, "config", "config.json")
        with open(config_path, "r", encoding="utf-8") as f:
            build_data = json.load(f)
            assert isinstance(build_data, list)
            build_config = next(build_config for build_config in build_data if build_config.get("index") == int(index))
            return "device_place" in build_config.get("softwares", [])
    except:
        return False

def simulate_build(targets, device):
    """模拟构建过程，返回构建顺序"""
    devices = [device] if device != "all" else ["a2", "a3", "a5"]
    build_plan = []
    
    for dev in devices:
        print(f"\n设备类型: {dev}")
        for arg in targets:
            if arg == "npu":
                for index in ["1", "2", "4", "5", "6"]:
                    if device == "all" and not has_device_place(index) and dev != "a2":
                        print(f"  跳过 {index}，因为不涉及设备类型差异，已在 a2 中构建")
                        continue
                    print(f"  构建镜像 {index} ({dev})")
                    build_plan.append((index, dev))
            else:
                if device == "all" and not has_device_place(arg) and dev != "a2":
                    print(f"  跳过 {arg}，因为不涉及设备类型差异，已在 a2 中构建")
                    continue
                print(f"  构建镜像 {arg} ({dev})")
                build_plan.append((arg, dev))
    
    return build_plan

if __name__ == "__main__":
    print("=" * 60)
    print("验证 ./build.sh npu 构建逻辑")
    print("=" * 60)
    
    print("\n检查哪些 index 涉及 device_place:")
    for index in ["1", "2", "4", "5", "6"]:
        result = has_device_place(index)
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
