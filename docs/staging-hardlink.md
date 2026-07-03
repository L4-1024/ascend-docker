# Staging 方案：硬链接 + 拷贝

## 背景

Docker COPY 目录时，软链接会被原样保留为软链接（不解析），导致容器内文件指向不存在的路径。

## 解决方案

**混合策略**：
- **软件包**（.whl, .run 等）：硬链接 → 零磁盘开销
- **安装脚本**（install/*.sh）：拷贝 → 每次覆盖，确保最新

## 优势

| 文件类型 | 方式 | 磁盘开销 | 特点 |
|---------|------|---------|------|
| 软件包 | 硬链接 | 0 | 共享 inode，大文件友好 |
| 安装脚本 | 拷贝 | 极小 | 每次覆盖，保证最新 |

## 实现

`build_system/stage/preparer.py`：

```python
# 软件包：硬链接
os.link(src_file, dst_file)

# 安装脚本：拷贝（覆盖）
shutil.copy2(src_file, dst_file)
```

## 验证

**inode 对比**（软件包相同 = 硬链接）：
```bash
$ ls -i tmp/torch/2.11.0/amd64/torch-*.whl \
       tmp_versions/v4.1/5-cann-torch/amd64/torch-*.whl
8783358 tmp/torch/2.11.0/amd64/torch-2.11.0+cpu-*.whl
8783358 tmp_versions/v4.1/5-cann-torch/amd64/torch-2.11.0+cpu-*.whl
```

**安装脚本**（独立文件）：
```bash
$ ls -la tmp_versions/v4.1/5-cann-torch/amd64/install/
-rwxr-xr-x 1 root root  976 Jul  3 06:11 install_cann.sh  # link count = 1
```

**Docker COPY 验证**：
```bash
$ docker build -f test.dockerfile .
# 容器内
$ ls -la /tmp/stage/install/
-rwxr-xr-x 1 root root  976 Jul  3 06:11 install_cann.sh  # ✅ 普通文件
$ head -3 /tmp/stage/install/install_cann.sh
#!/usr/bin/env bash
# software: cann_common
```

## 性能

- **磁盘占用**：软件包 0（硬链接），脚本极小（几 KB）
- **构建时间**：与直接拷贝相同（Docker 需要将实际数据拷贝到容器）
  - Context transfer: ~2GB in 13s
  - COPY: ~12s

## 对比

| 方案 | 软件包 | 脚本 | Docker COPY |
|------|--------|------|-------------|
| 全软链接 | ❌ 保留为软链接 | ❌ 保留为软链接 | ❌ 失败 |
| 全硬链接 | ✅ 零开销 | ✅ 零开销 | ✅ 成功 |
| 全拷贝 | ❌ 100% 开销 | ✅ 每次覆盖 | ✅ 成功 |
| **混合（当前）** | ✅ 零开销 | ✅ 每次覆盖 | ✅ 成功 |

## 总结

混合方案兼顾了磁盘效率（大文件硬链接）和脚本新鲜度（每次覆盖拷贝）。
