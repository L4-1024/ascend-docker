
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
工具模块
提供下载、环境变量解析等通用功能
"""
import os
import json
import re
import subprocess
import logging
import concurrent.futures
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

SOFTWARE_PATH = os.path.join(PROJECT_ROOT, "tmp")
MAX_DOWNLOAD_WORKERS = 4

def resolve_env_var(value: str) -> str:
    """解析环境变量，支持 ${VAR:-default} 和 $VAR 格式"""
    if not value:
        return value
    pattern = r'\$\{([^:}]+)(?::-([^}]*))?\}'
    def replace_var(match):
        var_name = match.group(1)
        default_value = match.group(2) if match.group(2) else ''
        return os.environ.get(var_name, default_value)
    result = re.sub(pattern, replace_var, value)
    simple_pattern = r'\$(\w+)'
    result = re.sub(simple_pattern, lambda m: os.environ.get(m.group(1), m.group(0)), result)
    return result

def run_command(cmd, check=True):
    """Execute shell command with proper error handling"""
    try:
        result = subprocess.run(
            cmd,
            shell=True,
            check=check,
            capture_output=True,
            text=True
        )
        if result.stdout:
            logger.info(result.stdout.strip())
        return result
    except subprocess.CalledProcessError as e:
        logger.error(f"Command failed: {cmd}")
        logger.error(f"Error: {e.stderr}")
        raise

def download_file(download_url, cpu_arch_file_path):
    os.makedirs(os.path.dirname(cpu_arch_file_path), exist_ok=True)
    container_arch_file_path = cpu_arch_file_path.replace("x86_64", "amd64")
    container_arch_file_path = container_arch_file_path.replace("aarch64", "arm64")
    if os.path.exists(container_arch_file_path):
        logger.info(f"文件 {container_arch_file_path} 已存在，跳过下载")
        return
    # 添加超时和重试机制
    wget_cmd = ["wget", "--no-check-certificate", "--progress=dot:giga", "--timeout=30", "--tries=3", "-O", container_arch_file_path, download_url]
    run_command(" ".join(wget_cmd))

def download_cpu_arch_file(download_url, cpu_arch_file_path):
    os.makedirs(os.path.dirname(cpu_arch_file_path), exist_ok=True)
    if os.path.exists(cpu_arch_file_path):
        logger.info(f"文件 {cpu_arch_file_path} 已存在，跳过下载")
        return
    # 添加超时和重试机制
    wget_cmd = ["wget", "--no-check-certificate", "--progress=dot:giga", "--timeout=30", "--tries=3", "-O", cpu_arch_file_path, download_url]
    run_command(" ".join(wget_cmd))

def container_2_cpu(arch: str) -> str:
    """
    将常见架构字符串映射为内部使用的架构名。
    amd64 -> x86_64
    arm64 -> aarch64
    其他输入原样返回。
    """
    mapping = {
        "amd64": "x86_64",
        "arm64": "aarch64",
    }
    return mapping.get(arch, arch)

def package_name_2_container_arch(cpu_arch_file_path):
    container_arch_file_path = cpu_arch_file_path.replace("x86_64", "amd64")
    container_arch_file_path = container_arch_file_path.replace("aarch64", "arm64")
    if os.path.exists(cpu_arch_file_path):
        container_arch_file_path = cpu_arch_file_path.replace("x86_64", "amd64")
        container_arch_file_path = container_arch_file_path.replace("aarch64", "arm64")
        if os.path.exists(container_arch_file_path):
            logger.info(f"文件 {container_arch_file_path} 已存在，跳过移动")
            return
        cmd = f"mv -f {cpu_arch_file_path} {container_arch_file_path} || exit 1"
        logger.info(f"执行命令: {cmd}")
        run_command(cmd)

def get_software_version(software_name: str) -> str:
    software_path = os.path.join(PROJECT_ROOT, "config", "software.json")
    with open(software_path, "r", encoding="utf-8") as f:
        software_info = json.load(f)
        return software_info[software_name]["version"]

def download_uv(cpu_arch):
    uv_url = f"https://github.com/astral-sh/uv/releases/latest/download/uv-{cpu_arch}-unknown-linux-gnu.tar.gz"
    uv_file = f"{SOFTWARE_PATH}/uv/uv-{cpu_arch}-unknown-linux-gnu.tar.gz"
    logger.info(f"当前下载的uv包名为: uv-{cpu_arch}-unknown-linux-gnu.tar.gz 下载全路径地址为: {uv_url}")
    download_file(uv_url, uv_file)
    run_command(f"tar -xzf {uv_file} -C {SOFTWARE_PATH}/uv/")
    package_name_2_container_arch(f"{SOFTWARE_PATH}/uv/uv-{cpu_arch}-unknown-linux-gnu")

def download_latest_miniforge(cpu_arch):
    miniforge_url = f"https://mirrors.tuna.tsinghua.edu.cn/github-release/conda-forge/miniforge/LatestRelease/Miniforge3-Linux-{cpu_arch}.sh"
    miniforge_file = f"{SOFTWARE_PATH}/miniforge3/Miniforge3-Linux-{cpu_arch}.sh"
    logger.info(f"当前下载的Miniforge包名为: Miniforge3-Linux-{cpu_arch} 下载全路径地址为: {miniforge_url}")
    download_file(miniforge_url, miniforge_file)
    package_name_2_container_arch(miniforge_file)

def download_torch_npu(cpu_arch):
    logger.info(f"开始下载NPU版本的torch包, 架构: {cpu_arch}")
    torch_npu_urls = {
        "x86_64": "https://gitcode.com/Ascend/pytorch/releases/download/v26.0.0-pytorch2.10.0/torch_npu-2.10.0-cp313-cp313-manylinux_2_28_x86_64.whl",
        "aarch64": "https://gitcode.com/Ascend/pytorch/releases/download/v26.0.0-pytorch2.10.0/torch_npu-2.10.0-cp313-cp313-manylinux_2_28_aarch64.whl",
    }
    download_url = torch_npu_urls[cpu_arch]
    pkg_file = f"{SOFTWARE_PATH}/torch_npu/{os.path.basename(download_url)}"
    logger.info(f"当前下载的torch_npu包名为: {os.path.basename(pkg_file)} 下载全路径地址为: {download_url}")
    download_cpu_arch_file(download_url, pkg_file)

def download_mindie(cpu_arch):
    pkgs = ["mindie", "mindie-turbo"]
    prefix = "Ascend"
    linux_arch = f"linux-{cpu_arch}"
    mindie_version = get_software_version("mindie")
    mindie_version = resolve_env_var(mindie_version)
    
    for pkg in pkgs:
        pkg_name = f"{prefix}-{pkg}_{mindie_version}_{linux_arch}_abi1.run"
        if pkg == "mindie-turbo":
            linux_arch = f"linux_{cpu_arch}"
            pkg_name = f"{prefix}-{pkg}_{mindie_version}_py311_{linux_arch}.tar.gz"
        pkg_file = f"{SOFTWARE_PATH}/mindie{mindie_version}/{pkg_name}"
        download_url = f"https://ascend-repo.obs.cn-east-2.myhuaweicloud.com/MindIE/MindIE%20{mindie_version}/{pkg_name}?response-content-type=application/octet-stream"
        logger.info(f"当前下载的mindie包名为: {pkg_name} 下载全路径地址为: {download_url}")
        download_file(download_url, pkg_file)
        if pkg == "mindie-turbo":
            container_arch_file_path = pkg_file.replace("x86_64", "amd64")
            container_arch_file_path = container_arch_file_path.replace("aarch64", "arm64")
            cmd = f"tar -xzf {container_arch_file_path} -C {SOFTWARE_PATH}/mindie{mindie_version}/"
            logger.info(f"执行命令: {cmd}")
            run_command(cmd)

def download_mindstudio_jupyterlab(cpu_arch):
    logger.info(f"开始下载MindStudio Jupyterlab包, 架构: {cpu_arch}")
    os.makedirs(f"{SOFTWARE_PATH}/mindstudio_jupyter", exist_ok=True)
    download_url = f"https://ascend-repo.obs.cn-east-2.myhuaweicloud.com/MindStudio/MindStudio%208.2.RC1/mindstudio_insight_jupyterlab-8.2.1-py3-none-linux_{cpu_arch}.whl?response-content-type=application/octet-stream"
    pkg_file = f"{SOFTWARE_PATH}/mindstudio_jupyter/mindstudio_insight_jupyterlab-8.2.1-py3-none-linux_{cpu_arch}.whl"
    download_cpu_arch_file(download_url, pkg_file)

def download_nodejs(cpu_arch):
    version = "v22.22.0"
    arch = ""
    if cpu_arch == "x86_64":
        arch = "x64"
        container_arch = "amd64"
    elif cpu_arch == "aarch64":
        arch = "arm64"
        container_arch = "arm64"
    
    logger.info(f"开始下载Nodejs包, 架构: {cpu_arch}")
    os.makedirs(f"{SOFTWARE_PATH}/nodejs", exist_ok=True)
    download_url = f"https://nodejs.org/dist/{version}/node-{version}-linux-{arch}.tar.xz"
    pkg_file = f"{SOFTWARE_PATH}/nodejs/node-{version}-linux-{arch}.tar.xz"
    download_cpu_arch_file(download_url, pkg_file)
    if not os.path.exists(f"{SOFTWARE_PATH}/nodejs/node-linux-{container_arch}"):
        run_command(f"tar -xf {pkg_file} -C {SOFTWARE_PATH}/nodejs/")
        run_command(f"mv {SOFTWARE_PATH}/nodejs/node-{version}-linux-{arch} {SOFTWARE_PATH}/nodejs/node-linux-{container_arch}")

def download_sii():
    logger.info(f"开始下载SII包")
    os.makedirs(f"{SOFTWARE_PATH}/sii", exist_ok=True)
    download_url = f"https://dc-sh-public.tos-cn-shanghai.volces.com/sii-cli-linux"
    pkg_file = f"{SOFTWARE_PATH}/sii/sii"
    download_cpu_arch_file(download_url, pkg_file)
    run_command(f"chmod +x {pkg_file}")


def download_if_neccessary(index, container_arch):
    cpu_archs = []
    if container_arch is None:
        cpu_archs.append("x86_64")
        cpu_archs.append("aarch64")
    else:
        cpu_archs.append(container_2_cpu(container_arch))
    
    for cpu_arch in cpu_archs:
        if index == 1:
            download_uv(cpu_arch)
            download_nodejs(cpu_arch)
        elif index == 2:
            download_latest_miniforge(cpu_arch)
        elif index == 4:
            download_mindstudio_jupyterlab(cpu_arch)
            download_torch_npu(cpu_arch)
        elif index == 7:
            download_sii()
        else:
            logger.info(f"do not need to download package, current index is {index}, cpu arch is {cpu_arch}")
