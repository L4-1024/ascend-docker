#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import os
import subprocess
import time
import json
import argparse
import logging

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)

from tools import download_if_neccessary

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

GLOBAL_TAG = "v3.0"

COMMON_SYSTEM_PARAM = [
    "--provenance=false",
    "--progress=plain",
    "--network=host",
    "--memory=64g",
    "--memory-swap=-1",
    "--cache-from=type=local,src=/root/.cache/docker_buildx",
    "--cache-to=type=local,dest=/root/.cache/docker_buildx,mode=max",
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
    config_path = os.path.join(PROJECT_ROOT, "config", "config.json")
    with open(config_path, "r", encoding="utf-8") as f:
        build_data = json.load(f)
        assert isinstance(build_data, list)
        build_config = next(build_config for build_config in build_data if build_config.get("index") == index)
        build_config["softwares"] = [device if item == "device_place" else item for item in build_config["softwares"]]

        logger.info(f"======================= build_config softwares: {build_config['softwares']}")
        return build_config

def gen_markdown_table(data_list):
    """
    将字典列表转换为 Markdown 表格字符串
    :param data_list: 元素为字典的列表
    :return: Markdown 表格字符串
    """
    if not data_list:
        return ""
    headers = "| " + " | ".join(data_list[0].keys()) + " |"
    separator = "| " + " | ".join(["---"] * len(data_list[0])) + " |"
    rows = [
        "| " + " | ".join(str(item[key]) for key in data_list[0]) + " |"
        for item in data_list
    ]
    return "@".join([headers, separator] + rows)

def get_dest_image(softwares, tag, arch: str = None):
    if tag is None or tag == "":
        tag = GLOBAL_TAG
    software_path = os.path.join(PROJECT_ROOT, "config", "software.json")
    with open(software_path, "r", encoding="utf-8") as f:
        software_info = json.load(f)
        assert isinstance(software_info, dict)
        softwares_with_version = list(map(lambda s: f"{s}{software_info[s]['version'].lower()}", softwares))
        dest_image = f"swr.cn-north-4.myhuaweicloud.com/ascend-sact/{'-'.join(softwares_with_version)}:{tag}"
        if arch is not None:
            dest_image = f"{'-'.join(softwares_with_version)}:{tag}-{arch}"
        softwares_description = list(map(lambda software: {"software": software, "version": software_info[software]['version'].lower(), "description": software_info[software]['description']}, softwares))
        
        if softwares_description:
            image_description = gen_markdown_table(softwares_description)
        else:
            image_description = ""
        return dest_image, image_description

def get_base_image(index, arch, device):
    if index != "test":
        index = int(index)
    if index == 1 or index == "test":
        return "swr.cn-south-1.myhuaweicloud.com/ascendhub/ubuntu:24.04-base"
    else:
        base_params = get_build_params(index, device)["base"]
        base_image_index = base_params["index"]
        tag = base_params.get("tag", "")
        base_image,_ = get_dest_image(get_build_params(base_image_index, device)["softwares"],tag, arch)
        return base_image

def get_dockerfile(index, name):
    return os.path.join(PROJECT_ROOT, "dockerfiles", f"{index}-{name}.dockerfile")

def get_build_args(key_value):
    build_args = []
    for key, value in key_value.items():
        build_args.append("--build-arg")
        build_args.append(f"{key}={value}")
    return build_args

# def build_by_index(index):
#     build_params = get_build_params(int(arg))
#     dest_image, image_description = get_dest_image(build_params['softwares'], build_params['tag'])
#     dockerfile = f"./{build_params['index']}-{build_params['name']}.dockerfile"
#     build_args = get_build_args(build_params.get("arg", {}))
#     return dest_image, image_description, dockerfile, build_args

def build_single_image(arg, arch: str = None, device: str = "a2"):
    build_args = []
    if arg == "test":
        dest_image, image_description = "swr.cn-north-4.myhuaweicloud.com/ascend-sact/test:v1", "测试镜像"
        dockerfile = os.path.join(PROJECT_ROOT, "dockerfiles", "test.dockerfile")
    else:
        index = int(arg)
        build_params = get_build_params(index, device)
        download_if_neccessary(index, arch)
        dest_image, image_description = get_dest_image(build_params['softwares'], build_params['tag'], arch)
        dockerfile = os.path.join(PROJECT_ROOT, "dockerfiles", f"{build_params['index']}-{build_params['name']}.dockerfile")
        build_args = get_build_args(build_params.get("arg", {}))

        if index == 4:
            if device == "a2":
                ops = "ascend910b"
            else:
                ops = "ascend910_93"
            tmp_dockerfile = os.path.join(PROJECT_ROOT, "dockerfiles", "tmp.dockerfile")
            os.system(f"sed 's/DEVICE_PLACE_HOLDER/{ops}/g' {dockerfile} > {tmp_dockerfile}")
            dockerfile = tmp_dockerfile

    logger.info(f"开始构建镜像: {dest_image}，使用 Dockerfile: {dockerfile}，设备类型: {device}")
    start_time = time.time()

    tmp_dir = os.path.join(PROJECT_ROOT, "tmp")
    os.makedirs(tmp_dir, exist_ok=True)
    with open(os.path.join(tmp_dir, "ascend_install.md"), "w", encoding="utf-8") as f:
        f.write(f"{dest_image}\n\n")
        f.write(image_description.replace("@", "\n"))

    system_params = []
    system_params = [param.replace("DEST_ARCH", arch) for param in SYSTEM_PARAM_WITH_ARCH] if arch is not None else SYSTEM_PARAM_WITH_DOUBLE_ARCH.copy()
    system_params += COMMON_SYSTEM_PARAM
    release_image = build_params.get("release_image", False) if arg != "test" else False
    if release_image:
        if device == "a2":
            system_params += [
                "-t", f"swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:{GLOBAL_TAG}",
                "-t", "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a2-ubuntu:latest",
            ]
        elif device == "a3":
            system_params += [
                "-t", f"swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:{GLOBAL_TAG}",
                "-t", "swr.cn-north-4.myhuaweicloud.com/ascend-sact/ascend-a3-ubuntu:latest",
            ]
    
    docker_cmd = [
        "docker", "buildx", "build"
    ] + system_params + build_args + [
        "--build-arg", f"BASE_IMAGE={get_base_image(arg, arch, device)}",
        "--build-arg", f"DEST_IMAGE={dest_image}",
        "--build-arg", f"DEST_DESCRIPTION='{image_description}'",
        "--build-arg", "AUTHOR='Liao lile'",
        "--build-arg", f"DEVICE={device}",
        "-t", dest_image,
        "-f", dockerfile,
        PROJECT_ROOT
    ]

    logger.info(f"\n执行命令: {' '.join(docker_cmd)}")

    logs_dir = os.path.join(PROJECT_ROOT, "logs")
    os.makedirs(logs_dir, exist_ok=True)
    try:
        with open(os.path.join(logs_dir, f"{arg}.log"), "a", encoding="utf-8") as log_file:
            result = subprocess.run(
                docker_cmd,
                stdout=log_file,
                stderr=log_file,
                check=False
            )
    except Exception as e:
        logger.error(f"执行Docker命令时发生异常: {str(e)}")
        return False

    if result.returncode != 0:
        logger.error(f"镜像 {dest_image} 构建失败，请查看 {arg}.log 获取详细信息")
        return False

    end_time = time.time()
    elapsed_time = int(end_time - start_time)
    logger.info(f"\n====================={arg}  镜像 {dest_image} 构建完成，耗时 {elapsed_time} 秒 ======================== \n\n")
    return True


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

def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="Docker 镜像批量构建脚本", add_help=False)
    parser.add_argument(
        "targets",
        nargs="*",
        choices=["1", "2", "3", "4", "5", "6", "test", "npu"],
        help="指定要构建的版本，可一次指定多个，留空则默认构建 npu [1-6]序列",
    )
    parser.add_argument("--arch", choices=["amd64", "arm64"], default=None,
                        help="指定构建的目标架构，若不指定则使用默认多架构配置,并且推送SWR仓库; 开发环境选择amd64或者arm64")
    parser.add_argument("--device", choices=["a2", "a3", "all"], default="all",
                        help="指定设备类型，默认为 all（同时构建 a2 和 a3），特殊情况可指定单个设备类型")
    parser.add_argument("-h","--help", action="help", help="显示帮助信息并退出")
    args = parser.parse_args()

    # 若未传任何参数，则默认构建 npu 序列
    if not args.targets:
        args.targets = ["npu"]

    # 确定要构建的设备类型列表
    devices = [args.device] if args.device != "all" else ["a2", "a3"]

    # 验证并执行构建
    for device in devices:
        logger.info(f"开始构建 {device} 设备类型的镜像")
        for arg in args.targets:
            if arg == "npu":
                for index in ["1", "2", "4", "5", "6"]:
                    # 如果是all模式且该index不涉及device_place，只在第一个设备构建
                    if args.device == "all" and not has_device_place(index) and device == "a3":
                        logger.info(f"跳过 {index}，因为不涉及设备类型差异，已在 a2 中构建")
                        continue
                    build_single_image(index, args.arch, device)
            else:
                # 如果是all模式且该index不涉及device_place，只在第一个设备构建
                if args.device == "all" and not has_device_place(arg) and device == "a3":
                    logger.info(f"跳过 {arg}，因为不涉及设备类型差异，已在 a2 中构建")
                    continue
                build_single_image(arg, args.arch, device)

if __name__ == "__main__":
    main()
