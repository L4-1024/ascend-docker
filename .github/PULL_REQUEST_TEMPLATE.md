## 变更说明
<!-- 简要说明本次 PR 解决的问题或新增的能力 -->

## 变更类型
- [ ] 镜像分层 / Dockerfile / 构建脚本优化
- [ ] 软件栈版本升级或依赖冲突修复
- [ ] 校验门禁 / 文档 / 社区模板更新

## 提交前自检清单
- [ ] 已执行 `bash scripts/pre_release_check.sh` 且全部通过（零敏感信息/零禁止文件）
- [ ] 若涉及版本变更，已同步更新 `config/global-config.json`、`manifest.json`、`README.md` 与 `supported-image.md`
- [ ] 若涉及镜像改动，已通过 `verify-ascend-image --mode build-cpu`（如有 NPU 条件，附上 `runtime-npu` 结果）
