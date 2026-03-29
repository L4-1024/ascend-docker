#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Docker镜像构建脚本
支持单设备、多设备并发构建，自动处理依赖关系
"""
import sys
import os
import subprocess
import time
import json
import argparse
import logging
import re
from typing import Optional, List, Dict, Any

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)

from tools import (
    download_if_neccessary,
    resolve_env_var,
    run_command,
    container_2_cpu
)
from dependency_manager import set_project_root, has_device_place, get_build_dependencies
from parallel_builder import build_parallel_with_dependencies
from multi_device_builder import build_multi_device_parallel

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

set_project_root(PROJECT_ROOT)

software_path = os.path.join(PROJECT_ROOT, "config", "software.json")
with open(software_path, "r", encoding="utf-8") as f:
    software_info = json.load(f)
    global_tag_version = software_info.get("global_tag", {}).get("version", "test")
    # 解析GLOBAL_TAG中的环境变量
    GLOBAL_TAG = resolve_env_var(global_tag_version)

COMMON_SYSTEM_PARAM = [
    "--provenance=false",
    "--progress=plain",
    "--network=host",
    "--memory=64g",
    "--memory-swap=-1",
    "--build-arg", "BUILDKIT_KEEP_DIRS=1",
]

SYSTEM_PARAM_WITH_DOUBLE_ARCH = [
    "--platform", "linux/amd64,linux/arm64",
    "--push"
]

SYSTEM_PARAM_WITH_ARCH = [
    "--platform", "linux/DEST_ARCH",
    "--load"
]

def get_build_params(index, device):
    """获取构建参数"""
    config_path = os.path.join(PROJECT_ROOT, "config", "config.json")
    with open(config_path, "r", encoding="utf-8") as f:
        build_data = json.load(f)
        assert isinstance(build_data, list)
        build_config = next(
            build_config for build_config in build_data 
            if build_config.get("index") == index
        )
        build_config["softwares"] = [
            device if item == "device_place" else item 
            for item in build_config["softwares"]
        ]
        build_config["device"] = device
        return build_config

def get_dest_image(build_params, tag, arch=None):
    """获取目标镜像名称"""
    # 先解析tag中的环境变量
    if tag is not None:
        tag = resolve_env_var(tag)
    if tag is None or tag == "":
        tag = GLOBAL_TAG
    software_path = os.path.join(PROJECT_ROOT, "config", "software.json")
    with open(software_path, "r", encoding="utf-8") as f:
        software_info = json.load(f)
        assert isinstance(software_info, dict)
        softwares = build_params["softwares"]
        custom_image_name = build_params.get("custom_image_name")
        if custom_image_name is not None and custom_image_name != "":
            # 解析custom_image_name中的环境变量
            custom_image_name = resolve_env_var(custom_image_name)
            dest_image=f"swr.cn-north-4.myhuaweicloud.com/ascend-sact/{custom_image_name}:{tag}"
            device=build_params.get("device")
            if device is not None and device != "":
                dest_image=f"swr.cn-north-4.myhuaweicloud.com/ascend-sact/{custom_image_name}-{device}:{tag}"
        else:
            softwares_with_version = []
            for s in softwares:
                if s in software_info:
                    version = software_info[s]['version']
                    # 解析version中的环境变量
                    version = resolve_env_var(version)
                    softwares_with_version.append(f"{s}{version.lower()}")
                else:
                    softwares_with_version.append(s)
            dest_image = f"swr.cn-north-4.myhuaweicloud.com/ascend-sact/{'-'.join(softwares_with_version)}:{tag}"
        return dest_image

def get_base_image(index, arch, device):
    """获取基础镜像"""
    if index != "test":
        index = int(index)
    if index == 1 or index == "test":
        return "swr.cn-south-1.myhuaweicloud.com/ascendhub/ubuntu:24.04-base"
    else:
        base_params = get_build_params(index, device)["base"]
        base_image_index = base_params["index"]
        tag = base_params.get("tag", "")
        # 解析tag中的环境变量
        tag = resolve_env_var(tag)
        print(f"base_image_index: {base_image_index}, tag: {tag}, arch: {arch}, device: {device}")
        base_image = get_dest_image(
            get_build_params(base_image_index, device), tag, arch
        )
        return base_image

def extract_default_version(software_info, key):
    """从software.json中提取默认版本值"""
    logger.info(f"{key} is empty, trying to get default from software.json")
    sw_name_base = key.lower().replace("_version", "")
    sw_name_dash = sw_name_base.replace("_", "-")
    sw_name_underscore = sw_name_base.replace("-", "_")
    
    candidates = [sw_name_base, sw_name_dash, sw_name_underscore]
    for sw_name in candidates:
        if sw_name in software_info:
            version_str = software_info[sw_name]["version"]
            logger.info(f"{sw_name} version from software.json: {version_str}")
            if f"${key}:-" in version_str:
                resolved_value = version_str.split(f"${key}:-")[1].split("}")[0]
                logger.info(f"Extracted default {key}: {resolved_value}")
            else:
                resolved_value = resolve_env_var(version_str)
                logger.info(f"Resolved {key}: {resolved_value}")
            return resolved_value
    
    for sw_name, sw_info in software_info.items():
        if isinstance(sw_info, dict) and "version" in sw_info:
            version = sw_info["version"]
            if f"${key}:-" in version:
                import re
                pattern = r'\$\{' + key + r':-([^}]*)\}'
                match = re.search(pattern, version)
                if match:
                    resolved_value = match.group(1)
                    logger.info(f"Extracted default {key} from {sw_name}: {resolved_value}")
                    return resolved_value
            elif f"${key}" in version:
                temp_value = resolve_env_var(version)
                if temp_value:
                    logger.info(f"Resolved {key} from {sw_name}: {temp_value}")
                    return temp_value
    return ""

def _generate_description(build_params, device):
    """生成镜像描述信息"""
    software_path = os.path.join(PROJECT_ROOT, "config", "software.json")
    with open(software_path, "r", encoding="utf-8") as f:
        software_info = json.load(f)
    
    parts = []
    for sw in build_params.get("softwares", []):
        if sw == "device_place":
            sw = device
        if sw in software_info:
            version = software_info[sw].get("version", "")
            if version:
                version = resolve_env_var(version)
                parts.append(f"{sw}:{version}")
            else:
                parts.append(sw)
        else:
            parts.append(sw)
    
    return " | ".join(parts)

def get_build_args(key_value):
    """获取构建参数"""
    build_args = []
    # 加载software.json中的默认值
    software_path = os.path.join(PROJECT_ROOT, "config", "software.json")
    with open(software_path, "r", encoding="utf-8") as f:
        software_info = json.load(f)
    
    for key, value in key_value.items():
        # 解析value中的环境变量
        resolved_value = resolve_env_var(value)
        logger.info(f"Processing key: {key}, value: {value}, resolved_value: {resolved_value}")
        # 如果解析后的值为空，尝试从software.json中获取默认值
        if not resolved_value:
            resolved_value = extract_default_version(software_info, key)
        logger.info(f"Final value for {key}: {resolved_value}")
        build_args.append("--build-arg")
        build_args.append(f"{key}={resolved_value}")
    logger.info(f"Final build args: {build_args}")
    return build_args

def write_ascend_install_md(dest_image, build_params):
    """生成 ascend_install.md 文件，记录镜像信息及软件清单"""
    tmp_dir = os.path.join(PROJECT_ROOT, "tmp")
    os.makedirs(tmp_dir, exist_ok=True)
    md_path = os.path.join(tmp_dir, "ascend_install.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(f"**一键获取镜像**\n\n")
        f.write(f"```docker pull {dest_image}```\n\n")
        f.write(f"**构建时间:** {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime())}\n\n")
        # 追加软件信息表格
        f.write("## 软件信息\n")
        f.write("| 软件名称 | 版本 | 备注 |\n")
        f.write("|----------|------|------|\n")
        software_path = os.path.join(PROJECT_ROOT, "config", "software.json")
        with open(software_path, "r", encoding="utf-8") as sf:
            software_info = json.load(sf)
            for sw in build_params['softwares']:
                if sw in software_info:
                    version = software_info[sw]['version'] if software_info[sw]['version'] else '-'
                    description = software_info[sw].get('description', '-')
                    f.write(f"| {sw} | {version} | {description} |\n")
    
    image_path = os.path.join(tmp_dir, "image.info")
    with open(image_path, "w", encoding="utf-8") as f:
        f.write(f"{dest_image}\n")

def build_single_image(arg, arch=None, device="a2"):
    """构建单个镜像"""		  
    build_args = []		  
    if arg == "test":		  
        dest_image = "swr.cn-north-4.myhuaweicloud.com/ascend-sact/test:v1"
        dockerfile = os.path.join(PROJECT_ROOT, "dockerfiles", "test.dockerfile")
        release_image = False
    else:
        index = int(arg)
        build_params = get_build_params(index, device)
        download_if_neccessary(index, arch)
        dest_image = get_dest_image(build_params, build_params['tag'], arch)
        dockerfile = os.path.join(
            PROJECT_ROOT, "dockerfiles", 
            f"{build_params['index']}-{build_params['name']}.dockerfile"
        )
        build_args = get_build_args(build_params.get("arg", {}))
        release_image = build_params.get("release_image", False)

        if index == 4:
            ops = "ascend910b" if device == "a2" else "ascend910_93"
            tmp_dockerfile = os.path.join(PROJECT_ROOT, "tmp", f"tmp-{device}.dockerfile")
            # 删除现有的临时文件，确保每次生成新的文件
            if os.path.exists(tmp_dockerfile):
                os.remove(tmp_dockerfile)
            os.system(f"sed 's/DEVICE_PLACE_HOLDER/{ops}/g' {dockerfile} > {tmp_dockerfile}")
            dockerfile = tmp_dockerfile
        
    system_params = []
    system_params = [
        param.replace("DEST_ARCH", arch) for param in SYSTEM_PARAM_WITH_ARCH
    ] if arch is not None else SYSTEM_PARAM_WITH_DOUBLE_ARCH.copy()
    system_params += COMMON_SYSTEM_PARAM
    # 添加--no-cache参数，避免使用缓存的层
    system_params.append("--no-cache")
    
    ### release image 代表发布 swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:{GLOBAL_TAG}
    ### release latest 代表发布 swr.cn-north-4.myhuaweicloud.com/ascend-sact/{custom_image_name}-{device}:latest
    ### custome image 代表发布 swr.cn-north-4.myhuaweicloud.com/ascend-sact/{custom_image_name}-{device}:{tag}
   
    image_build_params = [
        "-t", dest_image,
    ]

    release_latest = build_params.get("release_latest", False)
    if release_image:
        if device == "a2":
            dest_image = f"swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:{GLOBAL_TAG}"
            image_build_params += [
                "-t", dest_image
            ]
            if release_latest:
                image_build_params += [
                    "-t", f"swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest",
                ]
        elif device == "a3":
            dest_image = f"swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:{GLOBAL_TAG}"
            image_build_params += [
                "-t", dest_image
            ]
            if release_latest:
                image_build_params += [
                    "-t", f"swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:latest",
                ]
    
    dest_description = _generate_description(build_params, device)
    
    docker_cmd = [
        "docker", "buildx", "build"
    ] + system_params + image_build_params + build_args + [
        "--build-arg", f"BASE_IMAGE={get_base_image(arg, arch, device)}",
        "--build-arg", f"DEST_IMAGE={dest_image}",
        "--build-arg", f"DEST_DESCRIPTION={dest_description}",
        "--build-arg", "AUTHOR='Liao lile'",
        "--build-arg", f"DEVICE={device}",
        "-f", dockerfile,
        PROJECT_ROOT
    ]

    logger.info(f"开始构建镜像: {dest_image}，设备类型: {device}")
    start_time = time.time()
    write_ascend_install_md(dest_image, build_params)

    logger.info(f"\n执行命令: {' '.join(docker_cmd)}")

    logs_dir = os.path.join(PROJECT_ROOT, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    is_device_specific = arg in ["4", "5", "6","7"] and device in ["a2", "a3"]
    log_filename = f"{arg}-{device}.log" if is_device_specific else f"{arg}.log"
    try:
        with open(os.path.join(logs_dir, log_filename), "a", encoding="utf-8") as log_file:
            result = subprocess.run(
                docker_cmd,
                stdout=log_file,
                stderr=log_file,
                check=False
            )
            # 将 subprocess.run 的结果写入日志文件并添加时间戳
            timestamp = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime())
            log_file.write(f"\n--- 构建结果 [{timestamp}] ---\n")
            log_file.write(f"构建耗时: {int(time.time() - start_time)} 秒\n")
            log_file.write(f"构建状态: {'成功' if result.returncode == 0 else '失败'}\n")
            log_file.write(f"返回码: {result.returncode}\n")
            log_file.write(f"构建命令: {' '.join(result.args)}\n")
            if result.stdout is not None:
                log_file.write(f"标准输出: {result.stdout}\n")
            if result.stderr is not None:
                log_file.write(f"标准错误: {result.stderr}\n")
    except Exception as e:
        logger.error(f"执行Docker命令时发生异常: {str(e)}")
        return False

    if result.returncode != 0:
        logger.error(f"镜像 {dest_image} 构建失败，请查看 {log_filename} 获取详细信息")
        return False

    end_time = time.time()
    elapsed_time = int(end_time - start_time)
    logger.info(f"\n====================={arg}  镜像 {dest_image} 构建完成，耗时 {elapsed_time} 秒 ======================== \n\n")
    return True

def prepare_build_targets(args):
    """准备构建目标"""
    build_targets = []
    for target in args.targets:
        if target == "npu":
            build_targets.extend(["1", "2", "4", "5", "6","7"])
        else:
            build_targets.append(target)
    return build_targets

def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description="Docker 镜像批量构建脚本", 
        add_help=False
    )
    parser.add_argument(
        "targets",
        nargs="*",
        choices=["1", "2", "3", "4", "5", "6", "7", "test", "npu"],
        help="指定要构建的版本，可一次指定多个，留空则默认构建 npu [1-6]序列",
    )
    parser.add_argument('-a',"--arch", 
        choices=["amd64", "arm64"], 
        default=None,
        help="指定构建的目标架构，若不指定则使用默认多架构配置,并且推送SWR仓库; 开发环境选择amd64或者arm64"
    )
    parser.add_argument('-d',"--device", 
        choices=["a2", "a3", "all"], 
        default="all",
        help="指定设备类型，默认为 all（同时构建 a2 和 a3），特殊情况可指定单个设备类型"
    )
    parser.add_argument('-p',"--parallel", 
        action="store_true", 
        default=True,
        help="启用并行构建模式（默认启用），使用 --no-parallel 禁用"
    )
    parser.add_argument(
        "--no-parallel", 
        action="store_false",
        dest="parallel",
        help="禁用并行构建模式，使用串行构建"
    )
    parser.add_argument('-w',"--workers", 
        type=int, 
        default=2,
        help="并行构建的最大工作线程数，默认为2"
    )
    parser.add_argument('-h',"--help", 
        action="help", 
        help="显示帮助信息并退出"
    )
    args = parser.parse_args()

    if not args.targets:
        args.targets = ["npu"]

    devices = [args.device] if args.device != "all" else ["a2", "a3"]
    
    if args.device == "all" and args.parallel:
        logger.info(f"使用多设备并发构建模式，设备类型: {devices}，最大工作线程数: {args.workers}")
        build_targets = prepare_build_targets(args)
        build_multi_device_parallel(build_targets, args.arch, devices, args.workers, build_single_image)
    else:
        for device in devices:
            logger.info(f"开始构建 {device} 设备类型的镜像")
            build_targets = prepare_build_targets(args)
            
            if args.parallel:
                logger.info(f"使用并行构建模式，最大工作线程数: {args.workers}")
                build_parallel_with_dependencies(build_targets, args.arch, device, args.workers, build_single_image)
            else:
                for target in build_targets:
                    build_single_image(target, args.arch, device)

if __name__ == "__main__":
    main()