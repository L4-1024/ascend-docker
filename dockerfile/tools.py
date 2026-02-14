
import os
import json
import ssl

SOFTWARE_PATH="./tmp"

def download_file(download_url, cpu_arch_file_path):
    os.makedirs(os.path.dirname(cpu_arch_file_path), exist_ok=True)
    container_arch_file_path=  cpu_arch_file_path.replace("x86_64", "amd64")
    container_arch_file_path=  container_arch_file_path.replace("aarch64", "arm64")
    if os.path.exists(container_arch_file_path):
        print(f"文件 {container_arch_file_path} 已存在，跳过下载")
        return
    wget_cmd = ["wget","--no-check-certificate","--progress=dot:giga","-O", container_arch_file_path, download_url]
    os.system(" ".join(wget_cmd))

def download_cpu_arch_file(download_url, cpu_arch_file_path):
    os.makedirs(os.path.dirname(cpu_arch_file_path), exist_ok=True)
    if os.path.exists(cpu_arch_file_path):
        print(f"文件 {cpu_arch_file_path} 已存在，跳过下载")
        return
    wget_cmd = ["wget","--no-check-certificate","--progress=dot:giga","-O", cpu_arch_file_path, download_url]
    os.system(" ".join(wget_cmd))

def conntainer_2_cpu(arch: str) -> str:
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
    container_arch_file_path=  cpu_arch_file_path.replace("x86_64", "amd64")
    container_arch_file_path=  container_arch_file_path.replace("aarch64", "arm64")
    if os.path.exists(cpu_arch_file_path):
        container_arch_file_path = cpu_arch_file_path.replace("x86_64", "amd64")
        container_arch_file_path = container_arch_file_path.replace("aarch64", "arm64")
        if os.path.exists(container_arch_file_path):
            print(f"文件 {container_arch_file_path} 已存在，跳过移动")
            return
        cmd = f"mv -f {cpu_arch_file_path} {container_arch_file_path} || exit 1"
        print(f"执行命令: {cmd}")
        os.system(cmd)

def get_software_version(software_name: str) -> str:
    with open("software.json", "r", encoding="utf-8") as f:
        software_info = json.load(f)
        return software_info[software_name]["version"]

def download_uv(cpu_arch):
    ## 下载最新版本的uv包
    uv_url=f"https://github.com/astral-sh/uv/releases/latest/download/uv-{cpu_arch}-unknown-linux-gnu.tar.gz"
    uv_file=f"{SOFTWARE_PATH}/uv/uv-{cpu_arch}-unknown-linux-gnu.tar.gz"
    print(f"当前下载的uv包名为: uv-{cpu_arch}-unknown-linux-gnu.tar.gz 下载全路径地址为: {uv_url}")
    download_file(uv_url, uv_file)
    os.system(f"tar -xzf {uv_file} -C {SOFTWARE_PATH}/uv/")
    package_name_2_container_arch(f"{SOFTWARE_PATH}/uv/uv-{cpu_arch}-unknown-linux-gnu")

def download_latest_miniforge(cpu_arch):
    ### https://mirrors.tuna.tsinghua.edu.cn/github-release/conda-forge/miniforge/LatestRelease/Miniforge3-Linux-aarch64.sh
    ### https://mirrors.tuna.tsinghua.edu.cn/github-release/conda-forge/miniforge/LatestRelease/Miniforge3-Linux-x86_64.sh
    ## amd64-> x86_64, arm64-> aarch64
    miniforge_url=f"https://mirrors.tuna.tsinghua.edu.cn/github-release/conda-forge/miniforge/LatestRelease/Miniforge3-Linux-{cpu_arch}.sh"
    miniforge_file=f"{SOFTWARE_PATH}/miniforge3/Miniforge3-Linux-{cpu_arch}.sh"
    print(f"当前下载的Miniforge包名为: Miniforge3-Linux-{cpu_arch} 下载全路径地址为: {miniforge_url}")
    download_file(miniforge_url, miniforge_file)
    package_name_2_container_arch(miniforge_file)

def download_cann(cann_version, cpu_arch):
    pkgs =["toolkit","910b-ops","A3-ops","nnal"]
    cann_prefix = "Ascend-cann"
    cann_suffix=f"linux-{cpu_arch}.run"

    print(f"开始下载CANN包, 版本: {cann_version}, 架构: {cpu_arch}")
    def download_single(pkg):
        ## https://ascend-repo.obs.cn-east-2.myhuaweicloud.com/CANN/CANN%208.3.RC2/Ascend-cann-toolkit_8.3.RC2_linux-x86_64.run
        pkg_name = f"{cann_prefix}-{pkg}_{cann_version}_{cann_suffix}"
        pkg_file = f"{SOFTWARE_PATH}/cann{cann_version}/{pkg_name}"
        download_url = f"https://ascend-repo.obs.cn-east-2.myhuaweicloud.com/CANN/CANN%20{cann_version}/{pkg_name}?response-content-type=application/octet-stream"
        print(f"当前下载的CANN包名为: {pkg_name} 下载全路径地址为: {download_url}")
        download_file(download_url, pkg_file)
        package_name_2_container_arch(pkg_file)

    # for pkg in pkgs:
    #     download_single(pkg)
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor() as executor:
        futures = [executor.submit(download_single, pkg) for pkg in pkgs]
        concurrent.futures.wait(futures)

def download_cpu_torch(cpu_arch):
    print(f"开始下载CPU版本的torch包, 架构: {cpu_arch}")
    os.system(f"mkdir -p {SOFTWARE_PATH}/torch")
    cmd = f"pip wheel -r requirements/torch.txt --only-binary=:all: --platform manylinux2014_{cpu_arch} -w {SOFTWARE_PATH}/torch -i https://download.pytorch.org/whl/cpu --no-deps -j3"
    print(f"执行命令: {cmd}")
    os.system(cmd)

def download_torch_npu():
    print(f"开始下载NPU版本的torch包...........")
    url = f"https://pytorch-package.obs.cn-north-4.myhuaweicloud.com/pta/Daily/v2.9.0-7.3.0/20260207.3/pytorch_v2.9.0-7.3.0_py311.tar.gz"
    download_file(url, f"{SOFTWARE_PATH}/torch_npu/pytorch_v2.9.0-7.3.0_py311.tar.gz")
    os.system(f"tar -xzf {SOFTWARE_PATH}/torch_npu/pytorch_v2.9.0-7.3.0_py311.tar.gz -C {SOFTWARE_PATH}/torch_npu/")

def download_mindie(cpu_arch):
    ## https://ascend-repo.obs.cn-east-2.myhuaweicloud.com/MindIE/MindIE%202.2.RC1/Ascend-mindie_2.2.RC1_linux-x86_64_abi1.run?response-content-type=application/octet-stream

    ## https://ascend-repo.obs.cn-east-2.myhuaweicloud.com/MindIE/MindIE%202.2.RC1/Ascend-mindie-turbo_2.2.RC1_py311_linux_aarch64.tar.gz?response-content-type=application/octet-stream
    pkgs =["mindie","mindie-turbo"]
    prefix = "Ascend"
    linux_arch=f"linux-{cpu_arch}"
    mindie_version = get_software_version("mindie")
    for pkg in pkgs:
        pkg_name = f"{prefix}-{pkg}_{mindie_version}_{linux_arch}_abi1.run"
        if pkg == "mindie-turbo":
            linux_arch=f"linux_{cpu_arch}"
            pkg_name = f"{prefix}-{pkg}_{mindie_version}_py311_{linux_arch}.tar.gz"
        pkg_file = f"{SOFTWARE_PATH}/mindie{mindie_version}/{pkg_name}"
        download_url = f"https://ascend-repo.obs.cn-east-2.myhuaweicloud.com/MindIE/MindIE%20{mindie_version}/{pkg_name}?response-content-type=application/octet-stream"
        print(f"当前下载的mindie包名为: {pkg_name} 下载全路径地址为: {download_url}")
        download_file(download_url, pkg_file)
        if pkg == "mindie-turbo":
            container_arch_file_path=  pkg_file.replace("x86_64", "amd64")
            container_arch_file_path=  container_arch_file_path.replace("aarch64", "arm64")
            cmd = f"tar -xzf {container_arch_file_path} -C {SOFTWARE_PATH}/mindie{mindie_version}/"
            print(f"执行命令: {cmd}")
            os.system(cmd)

def download_mindstudio_jupyterlab(cpu_arch):
    print(f"开始下载MindStudio Jupyterlab包, 架构: {cpu_arch}")
    os.system(f"mkdir -p {SOFTWARE_PATH}/mindstudio_jupyter")
    download_url=f"https://ascend-repo.obs.cn-east-2.myhuaweicloud.com/MindStudio/MindStudio%208.2.RC1/mindstudio_insight_jupyterlab-8.2.1-py3-none-linux_{cpu_arch}.whl?response-content-type=application/octet-stream"
    pkg_file = f"{SOFTWARE_PATH}/mindstudio_jupyter/mindstudio_insight_jupyterlab-8.2.1-py3-none-linux_{cpu_arch}.whl"
    download_cpu_arch_file(download_url, pkg_file)

def download_nodejs(cpu_arch):
    version="v22.22.0"
    arch=""
    if cpu_arch == "x86_64":
        arch="x64"
        container_arch="amd64"
    elif cpu_arch == "aarch64":
        arch="arm64"
        container_arch="arm64"
    # https://nodejs.org/dist/v22.22.0/node-v22.22.0-linux-x64.tar.xz
    # https://nodejs.org/dist/v22.22.0/node-v22.22.0-linux-arm64.tar.xz
    print(f"开始下载Nodejs包, 架构: {cpu_arch}")
    os.system(f"mkdir -p {SOFTWARE_PATH}/nodejs")
    download_url=f"https://nodejs.org/dist/{version}/node-{version}-linux-{arch}.tar.xz"
    pkg_file = f"{SOFTWARE_PATH}/nodejs/node-{version}-linux-{arch}.tar.xz"
    download_cpu_arch_file(download_url, pkg_file)
    if not os.path.exists(f"{SOFTWARE_PATH}/nodejs/node-linux-{container_arch}"):
        os.system(f"tar -xf {pkg_file} -C {SOFTWARE_PATH}/nodejs/")
        os.system(f"mv {SOFTWARE_PATH}/nodejs/node-{version}-linux-{arch} {SOFTWARE_PATH}/nodejs/node-linux-{container_arch}")
    
def download_if_neccessary(index, container_arch):
    cpu_archs=[]     
    if container_arch is None:
        cpu_archs.append("x86_64")
        cpu_archs.append("aarch64")
    else:
        cpu_archs.append(conntainer_2_cpu(container_arch))
    for cpu_arch in cpu_archs:
        if index == 1:
            download_uv(cpu_arch)
            download_nodejs(cpu_arch)
        elif index == 2:
            download_latest_miniforge(cpu_arch)
        elif index == 4:
            download_cann(get_software_version("cann").upper(), cpu_arch)
            download_mindstudio_jupyterlab(cpu_arch)
            # download_cpu_torch(cpu_arch)
            download_torch_npu()
        elif index == 5:
            download_mindie(cpu_arch)
        else:
            print(f"do not need to download package, current index is {index}, cpu arch is {cpu_arch}")
