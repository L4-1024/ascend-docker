import re
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Artifact download and source wheel build execution."""
import os
import subprocess
import sys
import logging
import shlex
import stat
import glob
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed

from build_system.artifacts.metadata import (
    DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE,
    DOWNLOAD_ARTIFACTS,
    PROJECT_ROOT,
    SOURCE_WHEEL_ARTIFACTS,
    artifact_metadata,
    is_direct_download_prepare_step,
    is_source_artifact_prepare_step,
    pip_wheel_package_spec,
    prepare_steps_for_layer,
    resolve_env_var,
    source_artifact_build_arg_value,
    supported_prepare_steps,
)
from build_system.artifacts.paths import (
    artifact_cache_dir,
    artifact_cache_exists,
    container_arch_path,
    container_to_cpu_arch,
    cpu_to_container_arch,
    format_template,
    source_artifact_required_wheel_patterns,
    supported_cpu_arches,
    template_context,
)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
_logger = logging.getLogger(__name__)


def _layer_config_for_index(index):
    """Return layer config dict for one Docker layer index."""
    from build_system.config.loader import load_config_data
    for layer in load_config_data(PROJECT_ROOT):
        if int(layer["index"]) == int(index):
            return layer
    raise KeyError(f"未找到索引为 {index} 的构建配置")


def _prepare_steps_for_index(index):
    """Return prepare step names for one Docker layer index."""
    return prepare_steps_for_layer(_layer_config_for_index(index))


def _find_uv_binary():
    """Locate the uv binary, checking common install paths."""
    uv = shutil.which("uv")
    if uv:
        return uv
    for candidate in [
        os.path.expanduser("~/.local/bin/uv"),
        os.path.expanduser("~/.cargo/bin/uv"),
        "/usr/local/bin/uv",
    ]:
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return "uv"


def _verify_cpu_torch_wheel(name, index_url, tmp_dir, cache_dir):
    """Guard against accidental CUDA wheel pollution for CPU PyTorch artifacts."""
    if "/whl/cpu" not in (index_url or ""):
        return
    if name not in {"torch", "torchvision", "torchaudio"}:
        return

    # 1. Check unpacked .so files do not link CUDA runtime libraries
    for root, _, files in os.walk(tmp_dir):
        for fname in files:
            if not fname.endswith(".so") and ".so." not in fname:
                continue
            fpath = os.path.join(root, fname)
            try:
                proc = subprocess.run(
                    ["readelf", "-d", fpath],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                needed = proc.stdout if proc.returncode == 0 else ""
            except FileNotFoundError:
                with open(fpath, "rb") as fh:
                    blob = fh.read()
                needed = "libcudart.so" if b"libcudart.so" in blob else (
                    "libc10_cuda.so" if b"libc10_cuda.so" in blob else ""
                )
            if "libcudart.so" in needed or "libc10_cuda.so" in needed:
                raise RuntimeError(
                    f"CPU artifact {name} downloaded a CUDA-linked binary ({fname}); "
                    f"refusing to pack into {cache_dir}"
                )

    # 2. Verify packed wheel filename carries +cpu local version tag
    packed = glob.glob(os.path.join(cache_dir, f"{name}-*.whl"))
    if not packed or not any("+cpu-" in os.path.basename(w) for w in packed):
        raise RuntimeError(
            f"CPU artifact {name} did not produce a +cpu wheel in {cache_dir}: {packed}"
        )


def _run_pip_wheel_download(name, artifact, cpu_arch, device, cache_dir):
    """Download a pip wheel artifact using uv + wheel pack.

    pip download --platform fails against indexes that lack data-requires-python
    (e.g. the PyTorch CPU wheel index). We work around this by using uv to
    resolve and install the wheel into a temp directory, then repack it with
    ``wheel pack`` so the Docker build can COPY the resulting .whl file.
    """
    build_config = artifact.get("build", {})
    if not build_config:
        raise ValueError(f"pip_wheel artifact {name} missing build config")

    ctx = template_context(cpu_arch, artifact, device)
    package_spec = pip_wheel_package_spec(name, artifact, ctx)
    platform = resolve_env_var(build_config.get("platform_template", "")).format(cpu_arch=cpu_arch)
    python_version = resolve_env_var(build_config.get("python_version", "3.13"))
    abi = resolve_env_var(build_config.get("abi", "cp313"))
    index_url = resolve_env_var(build_config.get("index_url", ""))
    extra_index_urls = [resolve_env_var(u) for u in build_config.get("extra_index_urls", [])]

    uv_bin = _find_uv_binary()
    os.makedirs(cache_dir, exist_ok=True)
    tmp_dir = tempfile.mkdtemp(prefix=f"uv-dl-{name}-")
    try:
        install_cmd = [
            uv_bin, "pip", "install",
            "--target", tmp_dir,
            "--no-deps",
            "--python-platform", platform,
            "--python-version", python_version,
        ]
        if extra_index_urls:
            install_cmd.extend(["--index-strategy", "unsafe-best-match"])
        if index_url:
            install_cmd.extend(["--index-url", index_url])
        for url in extra_index_urls:
            install_cmd.extend(["--extra-index-url", url])
        install_cmd.append(package_spec)

        _logger.info("uv download artifact %s: %s -> %s", name, package_spec, cache_dir)
        result = subprocess.run(install_cmd, cwd=PROJECT_ROOT)
        if result.returncode != 0:
            raise RuntimeError(f"uv pip install failed for {name}: exit {result.returncode}")

        pack_cmd = [
            sys.executable, "-m", "wheel", "pack",
            tmp_dir,
            "--dest-dir", cache_dir,
        ]
        _logger.info("wheel pack %s -> %s", name, cache_dir)
        result = subprocess.run(pack_cmd, cwd=PROJECT_ROOT)
        if result.returncode != 0:
            raise RuntimeError(f"wheel pack failed for {name}: exit {result.returncode}")
        _verify_cpu_torch_wheel(name, index_url, tmp_dir, cache_dir)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    output_files = artifact.get("output_files", [])
    for pattern in output_files:
        full_pattern = os.path.join(cache_dir, format_template(pattern, ctx))
        if not glob.glob(full_pattern):
            raise RuntimeError(f"download for {name} did not produce expected: {full_pattern}")


def _run_direct_download_artifact(name, cpu_arch, device="a2"):
    """Execute one direct-download artifact prepare step."""
    artifact = DOWNLOAD_ARTIFACTS[name]
    cache_dir = artifact_cache_dir(name, artifact, cpu_arch, device)
    os.makedirs(cache_dir, exist_ok=True)

    method = artifact.get("method", "")
    if method == "pip_wheel":
        return _run_pip_wheel_download(name, artifact, cpu_arch, device, cache_dir)

    script = artifact.get("download_script")
    if not script:
        _logger.warning("artifact %s has no download_script, skipping", name)
        return

    script_path = os.path.join(PROJECT_ROOT, "config", "layers", script)
    if not os.path.exists(script_path):
        raise FileNotFoundError(f"download script not found: {script_path}")

    ctx = template_context(cpu_arch, artifact, device)
    env = os.environ.copy()
    env.update({
        "PROJECT_ROOT": PROJECT_ROOT,
        "ARTIFACT_CACHE_DIR": cache_dir,
        "ARTIFACT_NAME": name,
        "ARTIFACT_VERSION": ctx.get("version", ""),
        "CPU_ARCH": cpu_arch,
        "CONTAINER_ARCH": container_arch_path(cpu_arch),
        "DEVICE": device,
    })
    for key, value in ctx.items():
        env_key = f"ARTIFACT_CONTEXT_{key.upper()}"
        env[env_key] = str(value) if not isinstance(value, str) else value

    source = artifact.get("source", {})
    download_base_url = resolve_env_var(source["base_url"]) if source.get("base_url") else ""
    env["DOWNLOAD_BASE_URL"] = download_base_url
    env["DOWNLOAD_URL_TEMPLATE"] = source.get("url_template", "")

    output_files = artifact.get("output_files", [])
    env["WHEEL"] = format_template(output_files[0], ctx) if output_files else ""

    release_tag = ""
    if source.get("ref"):
        release_tag = source["ref"].format(version=ctx.get("version", ""))
    elif source.get("ref_env"):
        release_tag = resolve_env_var(os.environ.get(source["ref_env"], ctx.get("version", "")))
    env["RELEASE_TAG"] = release_tag

    st = os.stat(script_path)
    os.chmod(script_path, st.st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

    _logger.info("downloading artifact %s: %s -> %s", name, cpu_arch, cache_dir)
    result = subprocess.run(["bash", script_path], env=env, cwd=PROJECT_ROOT)
    if result.returncode != 0:
        raise RuntimeError(f"download script failed for {name}: exit {result.returncode}")


def _validate_source_artifacts(artifact_names, cpu_arch, device):
    """Verify that source-built wheel artifacts exist and are valid."""
    missing = []
    for name in artifact_names:
        artifact = SOURCE_WHEEL_ARTIFACTS[name]
        patterns = source_artifact_required_wheel_patterns(name, artifact, cpu_arch, device)
        for pattern in patterns:
            matches = glob.glob(pattern)
            if not matches:
                missing.append(pattern)
            else:
                for path in matches:
                    if not os.path.getsize(path):
                        missing.append(f"{path} (empty)")
    if missing:
        raise RuntimeError("源码构建批次未全部成功；已缓存成功产物。 " + "；".join(missing))



def _extract_version_vars_from_script(script_path):
    """从 build script 中提取版本变量（如 ${CANN_VERSION}, ${TORCH_VERSION}）"""
    import os
    full_path = os.path.join(PROJECT_ROOT, "config", "layers", script_path)
    try:
        with open(full_path, 'r') as f:
            content = f.read()
        
        # 匹配 ${VAR_NAME} 或 ${VAR_NAME:-default} 形式
        pattern = r'\$\{([A-Z_]+)(?::-[^}]*)?\}'
        matches = re.findall(pattern, content)
        
        # 过滤出版本变量（排除系统变量和内部变量）
        exclude = {'OUT_DIR', 'SOURCE_DIR', 'TARGETARCH', 'SCRIPT_DIR', 
                   'WHEEL_PATH', 'TORCH_NPU_WHEEL', 'TORCH_NPU_SUFFIX',
                   'CANN_ARCH_DIR', 'PYTHON', 'SOURCE_ARTIFACT_VERSION'}
        version_vars = sorted(set(m for m in matches if m not in exclude))
        
        return version_vars
    except FileNotFoundError:
        return []

def _build_source_wheel_artifact_single(name, cpu_arch, device):
    """Build one source wheel artifact using Docker."""
    artifact = SOURCE_WHEEL_ARTIFACTS[name]
    cache_dir = artifact_cache_dir(name, artifact, cpu_arch, device)
    os.makedirs(cache_dir, exist_ok=True)

    build_script = artifact.get("build_script", "")
    repo = artifact.get("repo", {})
    repo_url = repo.get("url", "")
    ref = resolve_env_var(artifact.get("version", ""))
    if repo.get("ref"):
        ref = repo["ref"].format(version=ref)

    _logger.info("building source artifact %s from %s ref=%s", name, repo_url, ref)

    base_image = resolve_env_var(DEFAULT_SOURCE_ARTIFACT_BASE_IMAGE)

    from build_system.config.loader import load_config_data
    layers = load_config_data(PROJECT_ROOT)

    build_args = [
        "--build-arg", f"BASE_IMAGE={base_image}",
        "--build-arg", f"SOURCE_ARTIFACT={name}",
        "--build-arg", f"SOURCE_ARTIFACT_VERSION={resolve_env_var(artifact.get('version', ''))}",
        "--build-arg", f"SOURCE_ARTIFACT_SCRIPT={build_script}",
        "--build-arg", f"SOURCE_REPO={repo_url}",
        "--build-arg", f"SOURCE_REF={ref}",
        "--build-arg", f"SOURCE_DEPTH={repo.get('depth', '')}",
    ]
    # 从 build script 中动态提取需要的版本变量
    version_vars = _extract_version_vars_from_script(build_script)
    for arg_name in version_vars:
        arg_value = source_artifact_build_arg_value(arg_name, device, layers)
        if arg_value:
            build_args.extend(["--build-arg", f"{arg_name}={arg_value}"])

    # entrypoint.sh 引用 PYTHON_VERSION（uv python install），vllm_ascend.sh 引用 DEVICE；
    # 这两者不一定出现在 build script 中（无脚本引用 PYTHON_VERSION），故显式从外部传入，
    # 避免 build.dockerfile 中 ARG 无默认值时 entrypoint 在 set -u 下 unbound。
    passed_names = {a.split("=", 1)[0] for a in build_args if "=" in a and not a.startswith("-")}
    for arg_name in ("PYTHON_VERSION", "DEVICE"):
        if arg_name in passed_names:
            continue
        arg_value = source_artifact_build_arg_value(arg_name, device, layers)
        if arg_value:
            build_args.extend(["--build-arg", f"{arg_name}={arg_value}"])

    for parallel_var in ("MAX_JOBS", "CMAKE_BUILD_PARALLEL_LEVEL"):
        val = os.environ.get(parallel_var, "").strip()
        if val:
            build_args.extend(["--build-arg", f"{parallel_var}={val}"])

    # Prepare host context (copy dependency wheels to isolated per-job .source-context subdir)
    ctx_dir = _source_artifact_host_context_dir([name], cpu_arch, device)
    rel_ctx_dir = os.path.relpath(ctx_dir, PROJECT_ROOT)
    build_args.extend(["--build-arg", f"SOURCE_CONTEXT_DIR={rel_ctx_dir}"])

    dockerfile = os.path.join(PROJECT_ROOT, "config", "forge", "build.dockerfile")
    container_arch = cpu_to_container_arch(cpu_arch)
    # 走双节点 builder：amd64 本机原生、arm64 远程 ssh:// 节点原生（不再 QEMU）。
    builder = os.environ.get("BUILDX_BUILDER", "multi-arch-builder")
    builder_args = ["--builder", builder] if builder and builder != "default" else []
    cmd = [
        "docker", "buildx", "build",
        *builder_args,
        "--progress=plain",
        "--platform", f"linux/{container_arch}",
        "-f", dockerfile,
        *build_args,
        "-o", f"type=local,dest={cache_dir}",
        PROJECT_ROOT,
    ]

    _logger.info("docker buildx build for source artifact %s (arch=%s)", name, container_arch)
    docker_env = _source_artifact_docker_env()
    try:
        result = subprocess.run(cmd, cwd=PROJECT_ROOT, env=docker_env)
        if result.returncode != 0:
            raise RuntimeError(f"source artifact build failed for {name}: exit {result.returncode}")
    finally:
        shutil.rmtree(ctx_dir, ignore_errors=True)


def _build_source_wheel_artifacts(artifact_names, cpu_arch, device="a2"):
    """Build and cache source-built wheel artifacts."""
    status_failures = []
    for name in artifact_names:
        artifact = SOURCE_WHEEL_ARTIFACTS[name]
        patterns = source_artifact_required_wheel_patterns(name, artifact, cpu_arch, device)
        if patterns and all(
            any(_valid_wheel(p) for p in glob.glob(pattern))
            for pattern in patterns
        ):
            _logger.info(
                "source artifact %s cache valid, skip: arch=%s device=%s",
                name, container_arch_path(cpu_arch), device,
            )
            continue
        try:
            _build_source_wheel_artifact_single(name, cpu_arch, device)
        except Exception as exc:
            _logger.error("source artifact %s failed: %s", name, exc)
            status_failures.append(f"{name}: {exc}")

    missing_patterns = []
    for name in artifact_names:
        artifact = SOURCE_WHEEL_ARTIFACTS[name]
        patterns = source_artifact_required_wheel_patterns(name, artifact, cpu_arch, device)
        for pattern in patterns:
            if not any(glob.glob(pattern)):
                missing_patterns.append(pattern)

    if status_failures or missing_patterns:
        details = []
        if status_failures:
            details.append(f"失败状态: {status_failures}")
        if missing_patterns:
            details.append(f"缺失或无效产物: {missing_patterns}")
        raise RuntimeError("源码构建批次未全部成功；已缓存成功产物。 " + "；".join(details))


def _run_source_prepare_batch(index, source_steps, cpu_archs, device="a2"):
    """Run source-artifact prepare steps in parallel across architectures (amd64 + arm64 nodes)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    if len(cpu_archs) <= 1:
        for cpu_arch in cpu_archs:
            _logger.info(
                "prepare source steps %s, index=%s, arch=%s, device=%s",
                ",".join(source_steps), index, cpu_arch, device,
            )
            build_source_wheel_artifacts(source_steps, cpu_arch, device)
        return
    errors = []
    with ThreadPoolExecutor(max_workers=len(cpu_archs)) as executor:
        futures = {}
        for cpu_arch in cpu_archs:
            _logger.info(
                "prepare source steps (parallel) %s, index=%s, arch=%s, device=%s",
                ",".join(source_steps), index, cpu_arch, device,
            )
            futures[executor.submit(build_source_wheel_artifacts, source_steps, cpu_arch, device)] = cpu_arch
        for fut in as_completed(futures):
            arch_done = futures[fut]
            try:
                fut.result()
            except Exception as exc:
                _logger.error("source prepare failed for arch=%s: %s", arch_done, exc)
                errors.append(f"{arch_done}: {exc}")
    if errors:
        raise RuntimeError("跨架构源码构建批次失败: " + "; ".join(errors))


def _run_prepare_step(step, cpu_arch, device="a2"):
    """Execute one host-side artifact prepare step declared in metadata."""
    artifact = artifact_metadata(step)
    cached = artifact_cache_exists(step, artifact, cpu_arch, device)
    if cached is True:
        _logger.info(
            "%s cache exists, skip: arch=%s device=%s cache=%s",
            step, container_arch_path(cpu_arch),
            device if artifact.get("cache_reuse") == "device_bound" else "-",
            artifact_cache_dir(step, artifact, cpu_arch, device),
        )
        return

    if step in DOWNLOAD_ARTIFACTS:
        return _run_direct_download_artifact(step, cpu_arch, device)
    if step in SOURCE_WHEEL_ARTIFACTS:
        return _build_source_wheel_artifacts([step], cpu_arch, device)
    raise ValueError(f"不支持的准备步骤: {step}")


def prepare_build_dependencies(index, target_arch, device="a2", steps=None):
    """Prepare host-side software artifacts required before building one Docker layer.

    Args:
        index: Docker layer index used only for progress/error logs.
        target_arch: Docker target architecture (amd64/arm64) or None for all.
        device: Device key for device-bound artifacts.
        steps: Optional already-deduplicated artifact names to prepare.
    """
    if target_arch is None:
        cpu_archs = supported_cpu_arches()
    else:
        cpu_archs = [container_to_cpu_arch(target_arch)]

    if steps is None:
        prepare_steps = _prepare_steps_for_index(index)
    else:
        prepare_steps = list(steps)
        supported = supported_prepare_steps()
        unsupported = [s for s in prepare_steps if s not in supported]
        if unsupported:
            raise ValueError(f"不支持的准备步骤: {unsupported}")

    if not prepare_steps:
        _logger.info("do not need to download package, current index is %s", index)
        return

    direct_steps = [s for s in prepare_steps if is_direct_download_prepare_step(s)]
    source_steps = [s for s in prepare_steps if is_source_artifact_prepare_step(s)]

    if target_arch is None:
        for step in direct_steps:
            artifact = DOWNLOAD_ARTIFACTS[step]
            step_archs = [cpu_archs[0]] if artifact.get("cache_reuse") == "project_bound" else cpu_archs
            _logger.info("prepare step %s, index=%s, archs=%s, device=%s", step, index, ",".join(step_archs), device)
            for cpu_arch in step_archs:
                _run_prepare_step(step, cpu_arch, device)
        if source_steps:
            _run_source_prepare_batch(index, source_steps, cpu_archs, device)
        return

    for cpu_arch in cpu_archs:
        for step in direct_steps:
            _logger.info("prepare step %s, index=%s, arch=%s", step, index, cpu_arch)
            _run_prepare_step(step, cpu_arch, device)
        if source_steps:
            _logger.info("prepare source steps %s, index=%s, arch=%s, device=%s",
                         ",".join(source_steps), index, cpu_arch, device)
            build_source_wheel_artifacts(source_steps, cpu_arch, device)


def build_source_wheel_artifacts(artifact_names, cpu_arch, device="a2"):
    """Public batch entrypoint for source-built wheel cache preparation."""
    return _build_source_wheel_artifacts(artifact_names, cpu_arch, device)


def _run_command(cmd, check=True, stream=False, prefix=None, env=None):
    """Execute shell command with proper error handling."""
    if stream:
        _logger.info(f"执行命令: {cmd}")
        process = subprocess.Popen(
            cmd,
            shell=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
        )
        for line in process.stdout:
            _logger.info(f"{prefix or ''}{line.rstrip()}")
        process.wait()
        if check and process.returncode != 0:
            raise subprocess.CalledProcessError(process.returncode, cmd)
        return process
    else:
        result = subprocess.run(
            cmd,
            shell=True,
            capture_output=not stream,
            text=True,
            check=False,
            env=env,
        )
        if check and result.returncode != 0:
            raise subprocess.CalledProcessError(result.returncode, cmd, result.stdout, result.stderr)
        return result


def _valid_wheel(path):
    """检查 wheel 是否完整可读，避免复用中断下载留下的空文件。"""
    import shutil
    return os.path.exists(path) and os.path.getsize(path) > 0 and shutil.which("unzip") and _run_command(
        f"unzip -t {path} >/dev/null",
        check=False,
    ).returncode == 0


def _valid_cached_file(path):
    """Return whether a non-wheel cached file exists and is non-empty."""
    return os.path.exists(path) and os.path.getsize(path) > 0


def _source_artifact_batch_output_dir(artifact_names, cpu_arch, device):
    from build_system.artifacts.metadata import SOURCE_WHEEL_ARTIFACTS, SOFTWARE_PATH
    from build_system.artifacts.paths import artifact_cache_dir, cpu_to_container_arch, PROJECT_ROOT
    if len(artifact_names) == 1:
        artifact = SOURCE_WHEEL_ARTIFACTS[artifact_names[0]]
        return artifact_cache_dir(artifact_names[0], artifact, cpu_arch, device)
    digest = hashlib.sha256("|".join(artifact_names).encode("utf-8")).hexdigest()[:12]
    container_arch = cpu_to_container_arch(cpu_arch)
    return os.path.join(SOFTWARE_PATH, ".source-build", container_arch, device, digest)


def _source_artifact_host_context_dir(artifact_names, cpu_arch, device="a2"):
    """Create the smallest host-cache context required by source build scripts.
    
    Copies needed artifact wheels from cache/ to cache/.source-context/<arch>/
    so the Dockerfile can COPY them as /host_cache/ without transferring the
    entire multi-GB cache directory.
    """
    from build_system.artifacts.metadata import SOURCE_WHEEL_ARTIFACTS
    from build_system.artifacts.paths import cpu_to_container_arch, artifact_cache_dir
    from build_system.artifacts.metadata import SOFTWARE_PATH
    container_arch = cpu_to_container_arch(cpu_arch)
    tag_suffix = "-".join(artifact_names) if len(artifact_names) == 1 else "batch"
    context_root = os.path.join(SOFTWARE_PATH, ".source-context", f"{container_arch}-{device}-{tag_suffix}")
    shutil.rmtree(context_root, ignore_errors=True)
    os.makedirs(context_root, exist_ok=True)

    # Collect all host_context_artifacts dependencies
    host_artifact_names = set()
    for artifact_name in artifact_names:
        artifact = SOURCE_WHEEL_ARTIFACTS[artifact_name]
        for dep_name in artifact.get("host_context_artifacts", []):
            host_artifact_names.add(dep_name)

    # Copy each dependency's cache directory into the context root
    # Dependencies can be either download or source-wheel artifacts
    from build_system.artifacts.metadata import artifact_metadata as _artifact_metadata
    for dep_name in host_artifact_names:
        try:
            dep_artifact = _artifact_metadata(dep_name)
        except ValueError:
            _logger.warning("host-context: dependency %s not found in artifacts", dep_name)
            continue
        dep_version = resolve_env_var(dep_artifact.get("version", ""))
        dep_cache = artifact_cache_dir(dep_name, dep_artifact, cpu_arch, device)
        if os.path.isdir(dep_cache):
            dst = os.path.join(context_root, dep_name, dep_version, container_arch)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            def _hardlink_or_copy(src_file, dst_file):
                try:
                    if os.path.exists(dst_file):
                        os.unlink(dst_file)
                    os.link(src_file, dst_file)
                except OSError:
                    shutil.copy2(src_file, dst_file)

            shutil.copytree(dep_cache, dst, copy_function=_hardlink_or_copy, dirs_exist_ok=True)
            _logger.info("host-context: hardlinked %s -> %s", dep_cache, dst)

    return context_root


def _docker_config_can_record_activity(docker_config):
    activity_dir = os.path.join(docker_config, "buildx", "activity")
    try:
        os.makedirs(activity_dir, exist_ok=True)
        probe = os.path.join(activity_dir, f".write-probe-{os.getpid()}")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except OSError:
        return False


def _source_artifact_docker_env():
    """Return an env with writable Docker CLI state for buildx source builds."""
    import tempfile
    import threading
    from build_system.artifacts.metadata import SOFTWARE_PATH
    env = os.environ.copy()
    docker_config = env.get("DOCKER_CONFIG") or os.path.expanduser("~/.docker")
    if _docker_config_can_record_activity(docker_config):
        return env

    writable_root = os.path.join(SOFTWARE_PATH, ".docker-config")
    try:
        os.makedirs(writable_root, exist_ok=True)
        writable_config = tempfile.mkdtemp(prefix=f"{os.getpid()}-{threading.get_ident()}-", dir=writable_root)
        if os.path.isdir(docker_config):
            for item in os.listdir(docker_config):
                src = os.path.join(docker_config, item)
                dst = os.path.join(writable_config, item)
                if os.path.isdir(src):
                    shutil.copytree(src, dst, symlinks=True)
                else:
                    shutil.copy2(src, dst)
        env["DOCKER_CONFIG"] = writable_config
        return env
    except OSError:
        return env
