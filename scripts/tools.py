
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
工具模块
提供下载、环境变量解析等通用功能
"""
import os
import re
import subprocess
import sys
import logging
import shutil
import stat
import tarfile
import glob
import json
from dataclasses import dataclass
from urllib.parse import urljoin

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

SOFTWARE_PATH = os.path.join(PROJECT_ROOT, "tmp")
CANN_DOWNLOAD_BASE_URL = os.environ.get(
    "CANN_DOWNLOAD_BASE_URL",
    "https://ascend-repo.obs.cn-east-2.myhuaweicloud.com/CANN/CANN%20{version}/",
)
ARCH_MAPPINGS = {
    "amd64": {
        "container": "amd64",
        "cpu": "x86_64",
        "node": "x64",
    },
    "arm64": {
        "container": "arm64",
        "cpu": "aarch64",
        "node": "arm64",
    },
}
CPU_TO_CONTAINER_ARCH = {item["cpu"]: item["container"] for item in ARCH_MAPPINGS.values()}
CONTAINER_TO_CPU_ARCH = {item["container"]: item["cpu"] for item in ARCH_MAPPINGS.values()}
CPU_TO_NODE_ARCH = {item["cpu"]: item["node"] for item in ARCH_MAPPINGS.values()}
CPU_TO_RUST_TARGET = {
    "x86_64": "x86_64-unknown-linux-gnu",
    "aarch64": "aarch64-unknown-linux-gnu",
}


def load_devices(project_root=PROJECT_ROOT):
    devices_path = os.path.join(project_root, "config", "devices.json")
    with open(devices_path, "r", encoding="utf-8") as f:
        return json.load(f)


def enabled_devices(project_root=PROJECT_ROOT):
    return [
        device
        for device, info in load_devices(project_root).items()
        if info.get("enabled", True)
    ]


def cann_ops_packages(project_root=PROJECT_ROOT):
    return {
        device: info["cann_ops_package"]
        for device, info in load_devices(project_root).items()
        if info.get("enabled", True)
    }


def supported_cpu_arches():
    return list(CPU_TO_CONTAINER_ARCH.keys())


def cpu_to_container_arch(cpu_arch: str) -> str:
    return CPU_TO_CONTAINER_ARCH.get(cpu_arch, cpu_arch)


def container_to_cpu_arch(container_arch: str) -> str:
    return CONTAINER_TO_CPU_ARCH.get(container_arch, container_arch)


def node_arch_for_cpu(cpu_arch: str) -> str:
    return CPU_TO_NODE_ARCH.get(cpu_arch, cpu_arch)


def rewrite_cpu_arch_tokens(value: str) -> str:
    for cpu_arch, container_arch in CPU_TO_CONTAINER_ARCH.items():
        value = value.replace(cpu_arch, container_arch)
    return value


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
            text=True,
            encoding="utf-8",
            errors="replace"
        )
        if result.stdout:
            logger.info(result.stdout.strip())
        if result.stderr:
            logger.debug(result.stderr.strip())
        return result
    except subprocess.CalledProcessError as e:
        logger.error(f"Command failed: {cmd}")
        logger.error(f"Error: {e.stderr}")
        raise

def run_streaming_command(cmd, check=True):
    """Execute shell command without capturing output so download progress is visible."""
    logger.info(f"执行命令: {cmd}")
    result = subprocess.run(cmd, shell=True, check=False)
    if check and result.returncode != 0:
        raise subprocess.CalledProcessError(result.returncode, cmd)
    return result

def valid_tar_archive(path):
    """检查 tar 包是否可读取，避免复用中断下载留下的半截文件。"""
    if not os.path.exists(path):
        return False
    result = run_command(f"tar -tf {path} >/dev/null", check=False)
    return result.returncode == 0

def download_file(download_url, cpu_arch_file_path):
    os.makedirs(os.path.dirname(cpu_arch_file_path), exist_ok=True)
    container_arch_file_path = container_arch_path(cpu_arch_file_path)
    if os.path.exists(container_arch_file_path):
        logger.info(f"文件 {container_arch_file_path} 已存在，跳过下载")
        return
    # 添加超时和重试机制
    wget_cmd = ["wget", "--no-check-certificate", "--progress=dot:giga", "--timeout=30", "--tries=3", "-O", container_arch_file_path, download_url]
    run_streaming_command(" ".join(wget_cmd))

def download_cpu_arch_file(download_url, cpu_arch_file_path):
    os.makedirs(os.path.dirname(cpu_arch_file_path), exist_ok=True)
    if os.path.exists(cpu_arch_file_path):
        logger.info(f"文件 {cpu_arch_file_path} 已存在，跳过下载")
        return
    # 添加超时和重试机制
    wget_cmd = ["wget", "--no-check-certificate", "--progress=dot:giga", "--timeout=30", "--tries=3", "-O", cpu_arch_file_path, download_url]
    run_streaming_command(" ".join(wget_cmd))

def valid_wheel(path):
    """检查 wheel 是否完整可读，避免复用中断下载留下的空文件。"""
    return os.path.exists(path) and os.path.getsize(path) > 0 and shutil.which("unzip") and run_command(
        f"unzip -t {path} >/dev/null",
        check=False,
    ).returncode == 0

def package_name_2_container_arch(cpu_arch_file_path):
    container_arch_file_path = container_arch_path(cpu_arch_file_path)
    if os.path.exists(cpu_arch_file_path):
        if os.path.exists(container_arch_file_path):
            logger.info(f"文件 {container_arch_file_path} 已存在，跳过移动")
            return
        cmd = f"mv -f {cpu_arch_file_path} {container_arch_file_path} || exit 1"
        logger.info(f"执行命令: {cmd}")
        run_command(cmd)

def existing_container_arch_path(cpu_arch_file_path):
    """返回按下载规则实际落盘的路径。"""
    container_arch_file_path = container_arch_path(cpu_arch_file_path)
    if os.path.exists(container_arch_file_path):
        return container_arch_file_path
    return cpu_arch_file_path

def container_arch_path(cpu_arch_file_path):
    """将 CPU 架构命名路径转换为容器架构命名路径。"""
    return rewrite_cpu_arch_tokens(cpu_arch_file_path)

def remove_tree(path):
    """删除可能来自压缩包且权限异常的目录。"""
    def make_writable_and_retry(func, target_path, exc_info):
        del exc_info
        os.chmod(target_path, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
        func(target_path)

    if os.path.isdir(path):
        shutil.rmtree(path, onerror=make_writable_and_retry)

def download_uv(cpu_arch):
    uv_version = os.environ.get("UV_VERSION", "0.9.13")
    uv_base_url = os.environ.get(
        "UV_DOWNLOAD_BASE_URL",
        "https://gitcode.com/gh_mirrors/uv/uv/releases/download",
    ).rstrip("/")
    uv_url = f"{uv_base_url}/{uv_version}/uv-{cpu_arch}-unknown-linux-gnu.tar.gz"
    uv_file = f"{SOFTWARE_PATH}/uv/uv-{cpu_arch}-unknown-linux-gnu.tar.gz"
    logger.info(f"当前下载的uv包名为: uv-{cpu_arch}-unknown-linux-gnu.tar.gz 下载全路径地址为: {uv_url}")
    download_file(uv_url, uv_file)
    uv_archive = existing_container_arch_path(uv_file)
    if not valid_tar_archive(uv_archive):
        logger.warning(f"文件 {uv_archive} 不是有效 tar 包，删除后重新下载")
        os.remove(uv_archive)
        download_file(uv_url, uv_file)
        uv_archive = existing_container_arch_path(uv_file)
    container_dir = container_arch_path(uv_file[:-len(".tar.gz")])
    uv_bin = os.path.join(container_dir, "uv")
    uvx_bin = os.path.join(container_dir, "uvx")
    normalized_dir = os.path.join(SOFTWARE_PATH, "uv", container_arch_path(cpu_arch))
    if os.path.exists(uv_bin) and os.path.exists(uvx_bin):
        remove_tree(normalized_dir)
        shutil.copytree(container_dir, normalized_dir)
        logger.info(f"目录 {container_dir} 已存在，跳过解压")
        return

    remove_tree(container_dir)
    os.makedirs(container_dir, exist_ok=True)
    run_command(
        f"tar --no-same-owner --no-overwrite-dir --strip-components=1 "
        f"-xzf {uv_archive} -C {container_dir}"
    )
    remove_tree(normalized_dir)
    shutil.copytree(container_dir, normalized_dir)


def download_rustup(cpu_arch):
    """Download and cache a complete Rust toolchain for the target container architecture."""
    rust_target = CPU_TO_RUST_TARGET.get(cpu_arch)
    if not rust_target:
        raise ValueError(f"不支持的 Rust CPU 架构: {cpu_arch}")

    container_arch = container_arch_path(cpu_arch)
    cache_dir = os.path.join(SOFTWARE_PATH, "rustup", container_arch)
    rustc_bin = os.path.join(cache_dir, "rust", "bin", "rustc")
    cargo_bin = os.path.join(cache_dir, "rust", "bin", "cargo")
    if os.path.exists(rustc_bin) and os.path.exists(cargo_bin):
        logger.info(f"Rust toolchain 已存在，跳过下载: {cache_dir}")
        return

    dist_base_urls = os.environ.get(
        "RUST_DIST_BASE_URLS",
        "https://repo.huaweicloud.com/rustup/dist,"
        "https://mirrors.tuna.tsinghua.edu.cn/rustup/dist,"
        "https://mirrors.sjtug.sjtu.edu.cn/rust-static/dist,"
        "https://mirrors.aliyun.com/rustup/dist,"
        "https://rsproxy.cn/dist,"
        "https://static.rust-lang.org/dist",
    ).split(",")
    dist_base_urls = [url.rstrip("/") for url in dist_base_urls if url.strip()]
    archive_path = os.path.join(cache_dir, f"rust-stable-{rust_target}.tar.xz")

    run_command(f"mkdir -p {cache_dir} && rm -rf {os.path.join(cache_dir, 'rust')}")
    downloaded = False
    last_error = None
    for dist_base_url in dist_base_urls:
        manifest_url = f"{dist_base_url}/channel-rust-stable.toml"
        manifest_path = os.path.join(cache_dir, f"channel-rust-stable-{rust_target}.toml")
        try:
            download_cpu_arch_file(manifest_url, manifest_path)
            rust_url = rust_toolchain_url_from_manifest(manifest_path, rust_target)
            if rust_url.startswith("https://static.rust-lang.org/dist/"):
                rust_url = rust_url.replace("https://static.rust-lang.org/dist", dist_base_url, 1)
            download_cpu_arch_file(rust_url, archive_path)
            downloaded = True
            break
        except Exception as exc:
            last_error = exc
            logger.warning(f"Rust toolchain 下载失败，尝试下一个源 {dist_base_url}: {exc}")
            for path in (manifest_path, archive_path):
                if os.path.exists(path):
                    os.remove(path)

    if not downloaded:
        raise RuntimeError(f"Rust toolchain 下载失败: {last_error}")

    if not valid_tar_archive(archive_path):
        os.remove(archive_path)
        raise RuntimeError(f"Rust toolchain 压缩包无效: {archive_path}")

    with tarfile.open(archive_path) as tar:
        top_dirs = {member.name.split("/", 1)[0] for member in tar.getmembers() if member.name}
    source_dirs = [name for name in top_dirs if name.startswith("rust-") and name.endswith(rust_target)]
    if len(source_dirs) != 1:
        raise RuntimeError(f"Rust toolchain 压缩包顶层目录异常: {sorted(top_dirs)}")
    source_dir = os.path.join(cache_dir, source_dirs[0])
    remove_tree(source_dir)

    run_command(
        f"tar --no-same-owner --no-overwrite-dir -xf {archive_path} -C {cache_dir} && "
        f"cd {source_dir} && ./install.sh --prefix={cache_dir}/rust --disable-ldconfig && "
        f"rm -rf {source_dir}"
    )
    if not os.path.exists(rustc_bin) or not os.path.exists(cargo_bin):
        raise RuntimeError(f"Rust toolchain 产物无效或不存在: {cache_dir}")


def rust_toolchain_url_from_manifest(manifest_path, rust_target):
    """Read the stable channel manifest and return the rust package URL for a target triple."""
    section = f"[pkg.rust.target.{rust_target}]"
    in_section = False
    with open(manifest_path, encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if line.startswith("["):
                in_section = line == section
                continue
            if in_section and line.startswith("url = "):
                return line.split("=", 1)[1].strip().strip('"')
    raise RuntimeError(f"Rust manifest 中找不到目标架构: {rust_target}")


def download_latest_miniforge(cpu_arch):
    miniforge_url = f"https://mirrors.tuna.tsinghua.edu.cn/github-release/conda-forge/miniforge/LatestRelease/Miniforge3-Linux-{cpu_arch}.sh"
    miniforge_file = f"{SOFTWARE_PATH}/miniforge3/Miniforge3-Linux-{cpu_arch}.sh"
    logger.info(f"当前下载的Miniforge包名为: Miniforge3-Linux-{cpu_arch} 下载全路径地址为: {miniforge_url}")
    download_file(miniforge_url, miniforge_file)
    package_name_2_container_arch(miniforge_file)

def download_torch_npu(cpu_arch):
    logger.info(f"开始下载NPU版本的torch包, 架构: {cpu_arch}")
    container_arch = container_arch_path(cpu_arch)
    torch_npu_packages = {
        "x86_64": "torch_npu-2.10.0-cp313-cp313-manylinux_2_28_x86_64.whl",
        "aarch64": "torch_npu-2.10.0-cp313-cp313-manylinux_2_28_aarch64.whl",
    }
    pkg_file = f"{SOFTWARE_PATH}/torch_npu/{torch_npu_packages[cpu_arch]}"
    normalized_dir = f"{SOFTWARE_PATH}/torch_npu/{container_arch}"
    normalized_file = os.path.join(normalized_dir, "torch_npu.whl")
    if valid_wheel(pkg_file):
        logger.info(f"文件 {pkg_file} 已存在且校验通过，跳过下载")
        os.makedirs(normalized_dir, exist_ok=True)
        shutil.copy2(pkg_file, normalized_file)
        return
    if os.path.exists(pkg_file):
        logger.warning(f"文件 {pkg_file} 不是有效 wheel，删除后重新下载")
        os.remove(pkg_file)

    run_command(
        " ".join([
            sys.executable,
            "-m",
            "pip",
            "download",
            "--no-deps",
            "--only-binary=:all:",
            "--platform",
            f"manylinux_2_28_{cpu_arch}",
            "--python-version",
            "3.13",
            "--implementation",
            "cp",
            "--abi",
            "cp313",
            "-d",
            f"{SOFTWARE_PATH}/torch_npu",
            "torch-npu==2.10.0",
        ])
    )
    if not valid_wheel(pkg_file):
        raise RuntimeError(f"下载后的 torch_npu wheel 无效: {pkg_file}")
    os.makedirs(normalized_dir, exist_ok=True)
    shutil.copy2(pkg_file, normalized_file)

def download_mindstudio_jupyterlab(cpu_arch):
    logger.info(f"开始下载MindStudio Jupyterlab包, 架构: {cpu_arch}")
    container_arch = container_arch_path(cpu_arch)
    os.makedirs(f"{SOFTWARE_PATH}/mindstudio_jupyter", exist_ok=True)
    download_url = f"https://ascend-repo.obs.cn-east-2.myhuaweicloud.com/MindStudio/MindStudio%208.2.RC1/mindstudio_insight_jupyterlab-8.2.1-py3-none-linux_{cpu_arch}.whl?response-content-type=application/octet-stream"
    pkg_file = f"{SOFTWARE_PATH}/mindstudio_jupyter/mindstudio_insight_jupyterlab-8.2.1-py3-none-linux_{cpu_arch}.whl"
    download_cpu_arch_file(download_url, pkg_file)
    normalized_dir = f"{SOFTWARE_PATH}/mindstudio_jupyter/{container_arch}"
    os.makedirs(normalized_dir, exist_ok=True)
    shutil.copy2(pkg_file, os.path.join(normalized_dir, "mindstudio_jupyter.whl"))

def download_triton_ascend(cpu_arch):
    logger.info(f"开始下载triton-ascend包, 架构: {cpu_arch}")
    container_arch = container_arch_path(cpu_arch)
    triton_packages = {
        "x86_64": "triton_ascend-3.2.1-cp313-cp313-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
        "aarch64": "triton_ascend-3.2.1-cp313-cp313-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl",
    }
    package_name = triton_packages[cpu_arch]
    download_url = f"https://gitcode.com/Ascend/triton-ascend/releases/download/v3.2.1/{package_name}"
    pkg_file = f"{SOFTWARE_PATH}/triton_ascend/{package_name}"
    os.makedirs(f"{SOFTWARE_PATH}/triton_ascend", exist_ok=True)
    if not valid_wheel(pkg_file):
        if os.path.exists(pkg_file):
            logger.warning(f"文件 {pkg_file} 不是有效 wheel，删除后重新下载")
            os.remove(pkg_file)
        download_cpu_arch_file(download_url, pkg_file)
    normalized_dir = f"{SOFTWARE_PATH}/triton_ascend/{container_arch}"
    os.makedirs(normalized_dir, exist_ok=True)
    shutil.copy2(pkg_file, os.path.join(normalized_dir, "triton_ascend.whl"))

SOURCE_WHEEL_ARTIFACTS = {
    "onnxruntime_cann": {
        "version": "1.24.4",
        "wheel_glob": "onnxruntime_cann-1.24.4-*.whl",
        "normalized_wheels": ["onnxruntime_cann.whl"],
    },
    "torchvision_npu": {
        "version": "0.25.0",
        "wheel_glob": "torchvision_npu-*.whl",
        "normalized_wheels": ["torchvision_npu.whl"],
    },
    "torchcodec": {
        "version": "0.10.0",
        "wheel_glob": "torchcodec-0.10.0-*.whl",
        "normalized_wheels": ["torchcodec.whl"],
        "install_cann": "0",
    },
    "yunchang": {
        "version": "latest",
        "wheel_glob": "yunchang-*.whl",
        "normalized_wheels": ["yunchang.whl"],
        "install_cann": "0",
    },
    "mindie_sd": {
        "version": "v3.0.0",
        "wheel_glob": "mindiesd-*.whl",
        "normalized_wheels": ["mindiesd.whl"],
    },
    "sgl_kernel_npu": {
        "version": "latest",
        "wheel_glob": "*.whl",
        "normalized_wheels": ["deep_ep.whl", "sgl_kernel_npu.whl"],
    },
}


def build_source_wheel_artifact(artifact_name, cpu_arch):
    """Build and cache a source-built wheel artifact by exporting a Docker build output."""
    if artifact_name not in SOURCE_WHEEL_ARTIFACTS:
        raise ValueError(f"不支持的源码构建产物: {artifact_name}")

    artifact = SOURCE_WHEEL_ARTIFACTS[artifact_name]
    container_arch = container_arch_path(cpu_arch)
    cache_dir = os.path.join(SOFTWARE_PATH, artifact_name, container_arch)
    normalized_files = [
        os.path.join(cache_dir, normalized_wheel)
        for normalized_wheel in artifact["normalized_wheels"]
    ]
    wheel_pattern = os.path.join(cache_dir, artifact["wheel_glob"])
    os.makedirs(cache_dir, exist_ok=True)

    if all(valid_wheel(normalized_file) for normalized_file in normalized_files):
        logger.info(f"{artifact_name} 已存在且校验通过，跳过源码构建")
        return

    if len(normalized_files) == 1:
        for cached_wheel in sorted(glob.glob(wheel_pattern)):
            if valid_wheel(cached_wheel):
                shutil.copy2(cached_wheel, normalized_files[0])
                logger.info(f"复用已缓存的源码构建 wheel: {cached_wheel}")
                return

    cann_version = resolve_env_var(os.environ.get("CANN_VERSION", "9.0.0"))
    python_version = resolve_env_var(os.environ.get("PYTHON_VERSION", "3.13"))
    mamba_env = resolve_env_var(os.environ.get("MAMBA_ENV", "ascend-torch"))
    torch_version = resolve_env_var(os.environ.get("TORCH_VERSION", "2.10.0"))
    mindie_version = resolve_env_var(os.environ.get("MINDIE_VERSION", "v3.0.0"))
    device = resolve_env_var(os.environ.get("DEVICE", "a2"))
    install_cann = resolve_env_var(os.environ.get("INSTALL_CANN", artifact.get("install_cann", "1")))
    base_image = os.environ.get(
        "SOURCE_ARTIFACT_BASE_IMAGE",
        "swr.cn-north-4.myhuaweicloud.com/ascend-sact/python3.13-ubuntu24.04:v3.7",
    )
    run_command(
        " ".join([
            "docker", "buildx", "build",
            "--platform", f"linux/{container_arch}",
            "--output", f"type=local,dest={cache_dir}",
            "--provenance=false",
            "--progress=plain",
            "--network=host",
            "--build-arg", f"BASE_IMAGE={base_image}",
            "--build-arg", f"CANN_VERSION={cann_version}",
            "--build-arg", f"PYTHON_VERSION={python_version}",
            "--build-arg", f"MAMBA_ENV={mamba_env}",
            "--build-arg", f"TORCH_VERSION={torch_version}",
            "--build-arg", f"MINDIE_VERSION={mindie_version}",
            "--build-arg", f"DEVICE={device}",
            "--build-arg", f"INSTALL_CANN={install_cann}",
            "--build-arg", f"SOURCE_ARTIFACT={artifact_name}",
            "-f", os.path.join(PROJECT_ROOT, "dockerfiles", "build-source-artifact.dockerfile"),
            PROJECT_ROOT,
        ])
    )
    invalid_files = [
        normalized_file
        for normalized_file in normalized_files
        if not valid_wheel(normalized_file)
    ]
    if invalid_files:
        raise RuntimeError(f"{artifact_name} 构建产物无效或不存在: {invalid_files}")


def build_onnxruntime_cann(cpu_arch):
    """Build and cache onnxruntime-cann through the generic source artifact builder."""
    build_source_wheel_artifact("onnxruntime_cann", cpu_arch)


def build_torchvision_npu(cpu_arch):
    """Build and cache torchvision-npu through the generic source artifact builder."""
    build_source_wheel_artifact("torchvision_npu", cpu_arch)


def build_torchcodec(cpu_arch):
    """Build and cache torchcodec through the generic source artifact builder."""
    build_source_wheel_artifact("torchcodec", cpu_arch)


def build_yunchang(cpu_arch):
    """Build and cache yunchang through the generic source artifact builder."""
    build_source_wheel_artifact("yunchang", cpu_arch)


def build_mindie_sd(cpu_arch):
    """Build and cache MindIE-SD through the generic source artifact builder."""
    build_source_wheel_artifact("mindie_sd", cpu_arch)


def build_sgl_kernel_npu(cpu_arch):
    """Build and cache sgl-kernel-npu through the generic source artifact builder."""
    build_source_wheel_artifact("sgl_kernel_npu", cpu_arch)

def download_nodejs(cpu_arch):
    version = "v22.22.0"
    arch = node_arch_for_cpu(cpu_arch)
    container_arch = cpu_to_container_arch(cpu_arch)
    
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

def valid_runfile(path):
    """检查 run 包是否已存在且非空。"""
    return os.path.exists(path) and os.path.getsize(path) > 0


def cann_package_download_arch(cpu_arch):
    """Return Huawei CANN download architecture token for a CPU arch."""
    return cpu_arch

def cann_common_package_names(cann_version):
    """返回跨设备共享的 CANN run 包名。"""
    return [
        f"Ascend-cann-toolkit_{cann_version}_linux-{{arch}}.run",
        f"Ascend-cann-nnal_{cann_version}_linux-{{arch}}.run",
    ]

def cann_device_package_names(cann_version, device):
    """返回设备专属的 CANN ops run 包名。"""
    ops_prefix = cann_ops_packages().get(device)
    if not ops_prefix:
        raise ValueError(f"不支持的设备类型: {device}")
    return [f"{ops_prefix}_{cann_version}_linux-{{arch}}.run"]

def cann_download_url(cann_version, package_name):
    """生成 CANN run 包下载地址，可通过 CANN_DOWNLOAD_BASE_URL 覆盖基础地址。"""
    base_url = CANN_DOWNLOAD_BASE_URL.format(version=cann_version)
    if not base_url.endswith("/"):
        base_url += "/"
    return urljoin(base_url, package_name)

def download_cann_packages(cpu_arch, cann_version, package_templates):
    """下载指定 CANN run 包模板，并同时准备 Dockerfile 使用的容器架构文件名。"""
    container_arch = container_arch_path(cpu_arch)
    download_arch = cpu_arch
    cann_dir = os.path.join(SOFTWARE_PATH, f"cann{cann_version}")
    os.makedirs(cann_dir, exist_ok=True)

    for name_template in package_templates:
        download_package_name = name_template.format(arch=download_arch)
        container_package_name = name_template.format(arch=container_arch)
        download_pkg_file = os.path.join(cann_dir, download_package_name)
        container_pkg_file = os.path.join(cann_dir, container_package_name)
        if valid_runfile(container_pkg_file):
            logger.info(f"文件 {container_pkg_file} 已存在，跳过下载")
            continue
        if valid_runfile(download_pkg_file):
            logger.info(f"文件 {download_pkg_file} 已存在，准备容器架构文件名 {container_pkg_file}")
        else:
            for stale in {download_pkg_file, container_pkg_file}:
                if os.path.exists(stale):
                    logger.warning(f"文件 {stale} 为空或无效，删除后重新下载")
                    os.remove(stale)
            download_cpu_arch_file(cann_download_url(cann_version, download_package_name), download_pkg_file)
            run_command(f"chmod +x {download_pkg_file}")
        if download_pkg_file != container_pkg_file:
            shutil.copy2(download_pkg_file, container_pkg_file)
            run_command(f"chmod +x {container_pkg_file}")

def download_cann_common(cpu_arch, cann_version=None):
    """提前下载跨设备共享的 CANN toolkit/NNAL run 包。"""
    cann_version = cann_version or resolve_env_var(os.environ.get("CANN_VERSION", "9.0.0"))
    download_cann_packages(cpu_arch, cann_version, cann_common_package_names(cann_version))

def download_cann_device_ops(cpu_arch, cann_version=None, device="a2"):
    """提前下载设备专属 CANN ops run 包。"""
    cann_version = cann_version or resolve_env_var(os.environ.get("CANN_VERSION", "9.0.0"))
    package_templates = cann_device_package_names(cann_version, device)
    download_cann_packages(cpu_arch, cann_version, package_templates)

    container_arch = container_arch_path(cpu_arch)
    package_name = package_templates[0].format(arch=container_arch)
    source_file = os.path.join(SOFTWARE_PATH, f"cann{cann_version}", package_name)
    normalized_dir = os.path.join(SOFTWARE_PATH, "cann_device", container_arch, device)
    os.makedirs(normalized_dir, exist_ok=True)
    shutil.copy2(source_file, os.path.join(normalized_dir, "ops.run"))


@dataclass(frozen=True)
class PrepareStep:
    handler: object
    needs_cann: bool = False
    needs_device: bool = False

    def run(self, cpu_arch, cann_version=None, device="a2"):
        if self.needs_cann and self.needs_device:
            return self.handler(cpu_arch, cann_version, device)
        if self.needs_cann:
            return self.handler(cpu_arch, cann_version)
        if self.needs_device:
            return self.handler(cpu_arch, device)
        return self.handler(cpu_arch)


PREPARE_STEPS = {
    "uv": PrepareStep(download_uv),
    "rustup": PrepareStep(download_rustup),
    "nodejs": PrepareStep(download_nodejs),
    "miniforge": PrepareStep(download_latest_miniforge),
    "cann_common": PrepareStep(download_cann_common, needs_cann=True),
    "mindstudio_jupyter": PrepareStep(download_mindstudio_jupyterlab),
    "torch_npu": PrepareStep(download_torch_npu),
    "sii": PrepareStep(lambda cpu_arch: download_sii()),
    "cann_device_ops": PrepareStep(download_cann_device_ops, needs_cann=True, needs_device=True),
    "triton_ascend": PrepareStep(download_triton_ascend),
    "onnxruntime_cann": PrepareStep(build_onnxruntime_cann),
    "torchvision_npu": PrepareStep(build_torchvision_npu),
    "torchcodec": PrepareStep(build_torchcodec),
    "yunchang": PrepareStep(build_yunchang),
    "mindie_sd": PrepareStep(build_mindie_sd),
    "sgl_kernel_npu": PrepareStep(build_sgl_kernel_npu),
}

SOURCE_ARTIFACT_PREPARE_STEPS = {
    "onnxruntime_cann",
    "torchvision_npu",
    "torchcodec",
    "yunchang",
    "mindie_sd",
    "sgl_kernel_npu",
}


def supported_prepare_steps():
    return set(PREPARE_STEPS)


def is_source_artifact_prepare_step(step):
    """Return whether a prepare step builds a cached source wheel artifact."""
    return step in SOURCE_ARTIFACT_PREPARE_STEPS


def run_prepare_step(step, cpu_arch, cann_version=None, device="a2"):
    """执行单个本地依赖准备步骤。"""
    prepare_step = PREPARE_STEPS.get(step)
    if prepare_step is None:
        raise ValueError(f"不支持的准备步骤: {step}")
    prepare_step.run(cpu_arch, cann_version, device)


def prepare_build_dependencies(
    index,
    target_arch,
    prepare_steps,
    cann_version=None,
    device="a2",
    include_source_artifacts=False,
):
    """准备指定构建层需要的本地离线依赖。"""
    if target_arch is None:
        cpu_archs = supported_cpu_arches()
    else:
        cpu_archs = [container_to_cpu_arch(target_arch)]

    prepare_steps = [
        step for step in prepare_steps
        if include_source_artifacts or not is_source_artifact_prepare_step(step)
    ]

    if not prepare_steps:
        logger.info(f"do not need to download package, current index is {index}")
        return

    for cpu_arch in cpu_archs:
        for step in prepare_steps:
            logger.info(f"prepare step {step}, current index is {index}, cpu arch is {cpu_arch}")
            run_prepare_step(step, cpu_arch, cann_version, device)
