#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import os
import subprocess
import time
import json
import argparse
from tools import download_if_neccessary

# 全局版本配置
GLOBAL_TAG = "v3.0"

COMMON_SYSTEM_PARAM = [
    "--provenance=false",  ## # 禁用构建溯源信息（避免附加不兼容字段）多架构构建时候依赖
    "--progress=plain",
    "--network=host",
    "--memory=64g",
    "--memory-swap=-1",
    "--cache-from=type=local,src=/root/.cache/docker_buildx",
    "--cache-to=type=local,dest=/root/.cache/docker_buildx,mode=max",
]

SYSTEM_PARAM_WITH_DOUBLE_ARCH = [
    "--platform","linux/amd64,linux/arm64",
    "--push"
]

SYSTEM_PARAM_WITH_ARCH = [
    "--platform","linux/DEST_ARCH",
    "--load"
]

def get_build_params(index, device):
    with open("config.json", "r", encoding="utf-8") as f:
        build_data = json.load(f)
        assert isinstance(build_data, list) 
        build_config = next(build_config for build_config in build_data if build_config.get("index") == index)
        build_config["softwares"] = [device if item == "device_place" else item for item in build_config["softwares"]]

        print(f"======================= build_config softwares: {build_config['softwares']}")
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
    with open("software.json", "r", encoding="utf-8") as f:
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
    return f"{index}-{name}.dockerfile"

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
    """
    构建指定的镜像
    :param arg: 构建参数(1/2/3/4/5/6/test)
    :param local: 是否本地构建(local, 当前支持amd64)
    :return: 构建成功返回True,失败返回False
    """
    # 确定镜像名称和Dockerfile路径
    build_args=[]
    if arg == "test":
        dest_image, image_description = f"swr.cn-north-4.myhuaweicloud.com/ascend-sact/test:v1", "测试镜像"
        dockerfile = "./test.dockerfile"
    else:
        index = int(arg)
        build_params = get_build_params(index, device)
        download_if_neccessary(index, arch)
        dest_image, image_description = get_dest_image(build_params['softwares'], build_params['tag'], arch)
        dockerfile = f"./{build_params['index']}-{build_params['name']}.dockerfile"
        build_args = get_build_args(build_params.get("arg", {}))

        ##### TODO 后续整改完善, 为了拆分cann镜像的构建，让其分层细化
        if index == 4:
            if device == "a2":
                ops = "ascend910b"
            else:
                ops = "ascend910_93"
            tmp_dockerfile = "./tmp.dockerfile"
            os.system(f"sed 's/DEVICE_PLACE_HOLDER/{ops}/g' {dockerfile} > {tmp_dockerfile}")
            dockerfile = tmp_dockerfile

    print(f"开始构建镜像: {dest_image}，使用 Dockerfile: {dockerfile}，设备类型: {device}")
    start_time = time.time()

    with open("tmp/ascend_install.md", "w", encoding="utf-8") as f:
        f.write(f"{dest_image}\n\n")
        f.write(image_description.replace("@", "\n"))

    system_params = []
    system_params = [param.replace("DEST_ARCH", arch) for param in SYSTEM_PARAM_WITH_ARCH] if arch is not None else SYSTEM_PARAM_WITH_DOUBLE_ARCH.copy()
    system_params += COMMON_SYSTEM_PARAM
    release_image = build_params.get("release_image", False)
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
    
    # 构建docker命令
    docker_cmd = [
        "docker", "buildx", "build"
    ] + system_params + build_args + [
        "--build-arg", f"BASE_IMAGE={get_base_image(arg,arch,device)}",
        "--build-arg", f"DEST_IMAGE={dest_image}",
        "--build-arg", f"DEST_DESCRIPTION='{image_description}'",
        "--build-arg", "AUTHOR='Liao lile'",
        "--build-arg", f"DEVICE={device}",
        "-t", dest_image,
        "-f", dockerfile,
        "."
    ]

    # 打印执行的命令
    print(f"\n执行命令: {' '.join(docker_cmd)}")

    # 执行构建命令并记录日志
    try:
        with open(f"logs/{arg}.log", "a", encoding="utf-8") as log_file:
            result = subprocess.run(
                docker_cmd,
                stdout=log_file,
                stderr=log_file,
                check=False
            )
    except Exception as e:
        print(f"执行Docker命令时发生异常: {str(e)}")
        return False

    # 检查构建结果
    if result.returncode != 0:
        print(f"镜像 {dest_image} 构建失败，请查看 {arg}.log 获取详细信息")
        return False

    # 计算耗时
    end_time = time.time()
    elapsed_time = int(end_time - start_time)
    print(f"\n====================={arg}  镜像 {dest_image} 构建完成，耗时 {elapsed_time} 秒 ======================== \n\n")
    return True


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
    parser.add_argument("--device", choices=["a2", "a3"], default="a2",
                        help="指定设备类型，默认为 a2")
    parser.add_argument("-h","--help", action="help", help="显示帮助信息并退出")
    args = parser.parse_args()

    # 若未传任何参数，则默认构建 npu 序列
    if not args.targets:
        args.targets = ["npu"]

    # 验证并执行构建
    for arg in args.targets:
        if arg == "npu":
            for index in ["1", "2", "4", "5", "6"]:
                build_single_image(index, args.arch, args.device)
        else:
            build_single_image(arg, args.arch, args.device)

if __name__ == "__main__":
    main()
