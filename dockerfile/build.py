#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import subprocess
import time
import json

def show_help():
    """显示帮助信息"""
    help_content = """
脚本说明：
此脚本用于构建不同版本的 Docker 镜像，支持通过参数指定构建版本，也可在无参数时按顺序构建所有版本。

版本映射关系：
1: ubuntu24.04-amd64
2: py311-312-ubuntu24.04-amd64
3.npu: cann8.2.rc2-910b-py311-ubuntu24.04-amd64
3.gpu: torch2.8.0-cuda12.9-py312-ubuntu24.04-amd64
4: mindspeed2.2.0-mindie2.2t30-torch2.8.0-cann8.2.rc2-910b-py311-ubuntu24.04-amd64
5: vllm0.11.0.dev-mindspeed2.2.0-mindie2.2t30-torch2.8.0-cann8.2.rc2-910b-py311-ubuntu24.04-amd64
5.sglang: sglang0.5.5.post3-mindspeed2.2.0-mindie2.2t30-torch2.8.0-cann8.2.rc2-910b-py311-ubuntu24.04-amd64
test: 测试镜像

使用方法：
1. 无参数运行：依次构建所有版本的镜像
   python build.py
2. 带参数运行：构建指定版本的镜像，可同时指定多个版本
   python build.py 1 2 3.npu 3.gpu 4 5 5.sglang test
3. 查看帮助信息：
   python build.py --help

注意事项：
- 参数只能是 1、2、3.npu、3.gpu、4、5、5.sglang、test，输入其他值会给出警告并跳过
- 构建日志会输出到 build.log 文件中
- 构建使用的参数为：--network=host --memory=4g --memory-swap=-1
    """
    print(help_content)

# 全局配置
GLOBAL_TAG = "v1.9.1"
ARCH="amd64"
SYSTEM_PARAM = [
    "--platform", "linux/amd64",
    "--output", "type=image,oci-mediatypes=true",
    "--progress=plain",
    "--network=host",
    "--memory=8g",
    "--memory-swap=-1"
]

def get_build_params(index):
    with open("config.json", "r", encoding="utf-8") as f:
        build_data = json.load(f)
        assert isinstance(build_data, list) and len(build_data) >= index
        return next(build_config for build_config in build_data if build_config.get("index") == index)

def get_dest_image(softwares, tag):
    if tag is None or tag == "":
        tag = GLOBAL_TAG
    with open("software.json", "r", encoding="utf-8") as f:
        software_info = json.load(f)
        assert isinstance(software_info, dict)
        softwares_with_version = list(map(lambda s: f"{s}{software_info[s]['version']}", softwares))
        dest_image = f"swr.cn-north-4.myhuaweicloud.com/ascend-sact/{'-'.join(softwares_with_version)}-{ARCH}:{tag}"
        
        softwares_description = list(map(lambda s: f"{s}:{software_info[s]['version']} ===> {software_info[s]['description']}", softwares))
        image_description = '@'.join(softwares_description)
        return dest_image, image_description

def get_base_image(index):
    if index == 1:
        return "swr.cn-south-1.myhuaweicloud.com/ascendhub/ubuntu:24.04-base"
    else:
        base_params = get_build_params(index)["base"]
        base_image_index = base_params["index"]
        tag = base_params.get("tag", "")
        base_image,_ = get_dest_image(get_build_params(base_image_index)["softwares"],tag)
        return base_image

def get_dockerfile(index, name):
    return f"{index}-{name}.dockerfile"

def get_build_args(key_value):
    build_args = []
    for key, value in key_value.items():
        build_args.append("--build-arg")
        build_args.append(f"{key}={value}")
    return build_args

def build_by_index(index):
    build_params = get_build_params(int(arg))
    dest_image, image_description = get_dest_image(build_params['softwares'], build_params['tag'])
    dockerfile = f"./{build_params['index']}-{build_params['name']}.dockerfile"
    build_args = get_build_args(build_params.get("arg", {}))
    return dest_image, image_description, dockerfile, build_args

def build_single_image(arg):
    """
    构建指定的镜像
    :param arg: 构建参数(1/2/3/4/5/6/test)
    :return: 构建成功返回True,失败返回False
    """
    # 确定镜像名称和Dockerfile路径
    build_args=[]
    if arg == "test":
        dest_image, image_description = f"test:v1", "测试镜像"
        dockerfile = "./test.dockerfile"
    else:
        build_params = get_build_params(int(arg))
        dest_image, image_description = get_dest_image(build_params['softwares'], build_params['tag'])
        dockerfile = f"./{build_params['index']}-{build_params['name']}.dockerfile"
        build_args = get_build_args(build_params.get("arg", {}))

    print(f"开始构建镜像: {dest_image}，使用 Dockerfile: {dockerfile}")
    start_time = time.time()

    # 构建docker命令
    docker_cmd = [
        "docker", "buildx", "build"
    ] + SYSTEM_PARAM + build_args + [
        "--build-arg", f"BASE_IMAGE={get_base_image(int(arg))}",
        "--build-arg", f"DEST_IMAGE={dest_image}",
        "--build-arg", f"DEST_DESCRIPTION={image_description}",
        "--build-arg", "AUTHOR=Liao lile",
        "-t", dest_image,
        "-f", dockerfile,
        "."
    ]
    # "--cache-from", "type=local,src=/liaolile/build-cache",
    # "--cache-to", "type=local,dest=/liaolile/build-cache,mode=max",

    # 打印执行的命令
    print(f"\n执行命令: {' '.join(docker_cmd)}")

    # 执行构建命令并记录日志
    try:
        with open(f"{arg}.log", "a", encoding="utf-8") as log_file:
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
    # 处理帮助参数
    if len(sys.argv) > 1 and sys.argv[1] == "--help":
        show_help()
        return

    # 确定要构建的参数列表
    if len(sys.argv) == 1:
        # 无参数时按顺序构建
        build_args = ["npu"]
    else:
        # 有参数时使用传入的参数
        build_args = sys.argv[1:]

    # 验证并执行构建
    valid_args = {"1", "2", "3", "4", "5", "6", "7", "test","npu"}
    for arg in build_args:
        if arg in valid_args:
            if arg == "npu":
               for index in ["1","2","4","5","6","7"]:
                    build_single_image(index)
            else:
                build_single_image(arg)
        else:
            print(f"警告：无效的参数 {arg}，参数只能是 1、2、3、4、5、6、7、test、npu")


if __name__ == "__main__":
    main()