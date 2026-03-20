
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

def batch_download(files):
    """批量并行下载文件"""
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_DOWNLOAD_WORKERS) as executor:
        future_to_file = {
            executor.submit(download_file, url, path): (url, path)
            for url, path in files
        }
        for future in concurrent.futures.as_completed(future_to_file):
            url, path = future_to_file[future]
            try:
                future.result()
                logger.info(f"✅ 下载完成: {os.path.basename(path)}")
            except Exception as exc:
                logger.error(f"❌ 下载失败 {url}: {exc}")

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

def download_cann(cann_version, cpu_arch):
    pkgs = ["toolkit", "910b-ops", "A3-ops", "nnal"]
    cann_prefix = "Ascend-cann"
    cann_suffix = f"linux-{cpu_arch}.run"

    logger.info(f"开始下载CANN包, 版本: {cann_version}, 架构: {cpu_arch}")
    
    # 准备下载任务列表
    download_tasks = []
    for pkg in pkgs:
        pkg_name = f"{cann_prefix}-{pkg}_{cann_version}_{cann_suffix}"
        pkg_file = f"{SOFTWARE_PATH}/cann{cann_version}/{pkg_name}"
        download_url = f"https://ascend-repo.obs.cn-east-2.myhuaweicloud.com/CANN/CANN%20{cann_version}/{pkg_name}?response-content-type=application/octet-stream"
        logger.info(f"当前下载的CANN包名为: {pkg_name} 下载全路径地址为: {download_url}")
        download_tasks.append((download_url, pkg_file))
    
    # 使用批量并行下载
    batch_download(download_tasks)
    
    # 批量处理文件重命名
    for pkg in pkgs:
        pkg_name = f"{cann_prefix}-{pkg}_{cann_version}_{cann_suffix}"
        pkg_file = f"{SOFTWARE_PATH}/cann{cann_version}/{pkg_name}"
        package_name_2_container_arch(pkg_file)

def download_cpu_torch(cpu_arch):
    logger.info(f"开始下载CPU版本的torch包, 架构: {cpu_arch}")
    torch_dir = os.path.join(SOFTWARE_PATH, "torch")
    os.makedirs(torch_dir, exist_ok=True)
    requirements_path = os.path.join(PROJECT_ROOT, "requirements", "torch.txt")
    cmd = f"pip wheel -r {requirements_path} --only-binary=:all: --platform manylinux2014_{cpu_arch} -w {torch_dir} -i https://download.pytorch.org/whl/cpu --no-deps -j3"
    logger.info(f"执行命令: {cmd}")
    run_command(cmd)

def download_torch_npu():
    logger.info(f"开始下载NPU版本的torch包...........")
    url = f"https://pytorch-package.obs.cn-north-4.myhuaweicloud.com/pta/Daily/v2.9.0-7.3.0/20260207.3/pytorch_v2.9.0-7.3.0_py311.tar.gz"
    download_file(url, f"{SOFTWARE_PATH}/torch_npu/pytorch_v2.9.0-7.3.0_py311.tar.gz")
    run_command(f"tar -xzf {SOFTWARE_PATH}/torch_npu/pytorch_v2.9.0-7.3.0_py311.tar.gz -C {SOFTWARE_PATH}/torch_npu/")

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

def download_nullclaw(cpu_arch):
    logger.info(f"开始下载Nullclaw包, 架构: {cpu_arch}")
    os.makedirs(f"{SOFTWARE_PATH}/nullclaw", exist_ok=True)
    download_url = f"https://github.com/nullclaw/nullclaw/releases/download/v2026.2.24/nullclaw-linux-{cpu_arch}.bin"
    pkg_file = f"{SOFTWARE_PATH}/nullclaw/nullclaw-linux-{cpu_arch}.bin"
    download_cpu_arch_file(download_url, pkg_file)
    run_command(f"chmod +x {pkg_file}")
    package_name_2_container_arch(pkg_file)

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
            download_nullclaw(cpu_arch)
        elif index == 2:
            download_latest_miniforge(cpu_arch)
        elif index == 4:
            cann_version = get_software_version("cann")
            resolved_cann_version = resolve_env_var(cann_version)
            download_cann(resolved_cann_version, cpu_arch)
            download_mindstudio_jupyterlab(cpu_arch)
            download_torch_npu()
        elif index == 5:
            download_mindie(cpu_arch)
        elif index == 7:
            download_sii()
        else:
            logger.info(f"do not need to download package, current index is {index}, cpu arch is {cpu_arch}")
