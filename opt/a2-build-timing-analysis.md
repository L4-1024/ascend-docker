# a2 v4.2 Multi-arch Build — 各层耗时分析

> 生成时间：2026-07-06
> 数据来源：`logs/build-a2-multi-push-5-9-20260706-204843.log`（screen log）+ `logs/build/{5,6,7,8-a2,9-a2}.log`（buildx 详细日志，当前 run 区段）
> 构建命令：`./build.sh --device a2 --force 5 6 7 8 9`（无 `--arch` → 多架构 push 到 SWR）
> Builder：`multi-arch-builder` 双节点原生（本地 amd64 + `ssh://arm` arm64）

## 背景

- 目标：从第 5 层开始，a2 全量最新覆盖重建并推送 SWR registry。
- 中途修复：layer7 `7-ascend-infer-engines.dockerfile` 第74行末尾续行符 `\` 把 `COPY` 吞进 `RUN`（`COPY: command not found`，exit 127），去掉续行符后通过。
- 结果：5 个 a2 镜像均为 linux/amd64 + linux/arm64 双架构 manifest，已 push 到 SWR。

## 总体：每层开始→结束（wall clock）

| 层 | 镜像 | 开始 | 结束 | 耗时 |
|---|---|---|---|---|
| 5 | ascend-cann-torch | 20:48:52 | 20:58:38 | **586s** (~9.8min) |
| 6 | infer-deps | 20:58:38 | 21:07:39 | **540s** (~9.0min) |
| 7 | ascend-infer-engines | 21:07:39 | 21:18:38 | **657s** (~11.0min) |
| 8 | ascend-device-a2 | 21:18:38 | 21:32:19 | **821s** (~13.7min) |
| 9 | ascend-a2-ubuntu | 21:32:19 | 21:35:30 | **190s** (~3.2min) |
| | **合计** | 20:48:52 | 21:35:30 | **~46.6min** |

## 分架构构建步骤耗时（实际编译/安装，amd64 与 arm64 并行）

各层 amd64/arm64 的 installer+stage 步骤耗时求和，以及最重步骤：

| 层 | amd64 步骤总和 | arm64 步骤总和 | 并行瓶颈(max) | 最重步骤 |
|---|---|---|---|---|
| 5 | ~178s | ~180s | ~180s | CANN toolkit 安装：amd64 119s / arm64 125s |
| 6 | ~210s | **~275s** | ~275s | pip 安装(installer 4/5)：amd64 142s / **arm64 233s** |
| 7 | **~343s** | ~245s | ~343s | 推理引擎装(installer 5/6)：**amd64 199s** / arm64 153s |
| 8 | **~349s** | ~276s | ~349s | CANN ops 装(installer 3/3)：amd64 226s / arm64 201s |
| 9 | ~35s | ~42s | ~42s | workspace 仓库/pip：amd64 34s / arm64 37s |

注：amd64 与 arm64 在 buildx 内并行执行，所以「构建步骤」阶段耗时 ≈ 两者最大值。

## 各层耗时构成（构建步骤 → 镜像 push → cache 导出）

buildx 三阶段顺序：① 双架构构建步骤（并行）→ ② 导出镜像+push manifest → ③ 导出 registry cache（mode=max）。

| 层 | ① 构建步骤 | ② 镜像 push | ③ cache 导出 | 合计(screen) |
|---|---|---|---|---|
| 5 | ~180s | ~145s | **261s** | 586s |
| 6 | ~275s | ~92s | 173s | 540s |
| 7 | ~343s | ~68s | **246s** | 657s |
| 8 | ~349s | ~109s | **363s** | 821s |
| 9 | ~42s | ~119s* | 29s | 190s |

*Layer 9 push 偏高是因为打两个 tag（ascend-release-a2 + ascend-a2-ubuntu）且含 workspace 仓库拷贝。

## 关键观察

1. **arm64 不是瓶颈**：除 layer 6 外，amd64 构建步骤反而更慢（L7 amd64 343s vs arm64 245s；L8 amd64 349s vs arm64 276s）。arm64 仅在 layer 6 的 pip 编译型包（numpy 等）上明显慢（233s vs 142s）。
2. **真正的耗时大头是 cache 导出（mode=max）**：L5/L7/L8 的 cache 导出都占 4-6 分钟，比构建步骤本身还重。这是把所有中间层缓存推到 SWR 的开销。若不需要跨机器 cache 复用，改 `mode=min` 或去掉 `--cache-to` 可显著加速。
3. **Layer 8 最慢（821s）**：CANN ops 安装(~226s) + 11 个 stage-1 分层 COPY + 巨大 cache 导出(363s，因 CANN 算子层多)。
4. **Layer 9 最快（190s）**：仅 workspace 仓库 + 元数据，无重型编译。
5. **staging 阶段可忽略**：每层缓存产物已预构建，staging 都是 hardlink/copy，<1s。

## 优化建议

- **关掉/缩减 `--cache-to mode=max`**：可砍掉约 1072s（≈18min）的 cache 导出开销，总时长从 ~47min 降到 ~29min。代价是后续重建无法复用 registry cache（但仍可用本地 buildkit cache）。改 `mode=min` 只导出最终层。
- **layer 6 arm64 pip 编译**：arm64 上 numpy 等从源码编译慢（233s）。可考虑预编译 wheel 或加 `--no-build-isolation` / 预装 binary wheel 到 cache。
- **layer 8 分层 COPY**：11 个 stage-1 COPY 可考虑合并减少层数，但主要时间在 cache 导出，收益有限。
- **并行构建多设备**：当前 a2 串行 5-9。若 a3/a5 同时构建，可用 `--workers` 并行不同 device（build.sh 默认 workers=2）。

## 附录：当前 run 日志区段定位

`logs/build/*.log` 是跨多次 run 追加的，分析时需隔离当前 run 区段（两个 `--- 构建结果` 标记之间）：

| 层 | 日志文件 | 当前 run 行范围 |
|---|---|---|
| 5 | logs/build/5.log | 1990-2712 |
| 6 | logs/build/6.log | 9491-11273 |
| 7 | logs/build/7.log | 3949-5185 |
| 8 | logs/build/8-a2.log | 1441-2036 |
| 9 | logs/build/9-a2.log | 1856-2593 |
