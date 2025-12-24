# README snapshot (2025-11-04 14:55)

以下为 README 0.6 章节的最新内容快照（精确旧块→新块替换后）：

```
0.6 工具链统一与静态检查治理（Docker 版）【✅ 已完成】
目标：保证开发/CI/CD 链路环境绝对一致，消除本地与远程的差异，避免低级错误中断。

工作项（精确旧块→新块）：
0.6.1.  ✅ 统一开发脚本: `tools/dev/dev.sh` 在容器内执行，新增 `fast-check` 快速闸门，支持“全局阈值 + 分层阈值”联合触发；未达阈值仅编译变更文件；达阈值逐文件运行变更测试与类型检查，失败只记录不阻断。
0.6.2.  ✅ 快速闸门参数与日志: 默认阈值 `FAST_CHECK_MIN_FILES=20`，分层 `FAST_CORE_MIN=8`、`FAST_TEST_MIN=12`、`FAST_OTHER_MIN=25`；日志落盘 `runtime_data/fast_gate/{compile|pytest|mypy}.log`，提示类字符串为英文。
0.6.3.  ✅ mutants 纳入但不阻断: 变更测试识别范围包含顶层 `tests/` 与 `mutants/tests/`；快速闸门逐文件执行并记录失败，不影响退出码；PR 完整闸门保留变异测试。
0.6.4.  ✅ CI Fast Gate 非阻断接入: `.github/workflows/ci.yml` 为 `push` 新增 `fast-gate` 作业，`continue-on-error: true`；设置分层阈值参数并上传快速闸门日志 artifacts；`pull_request` 保留完整质量闸门（ruff/mypy/pytest/契约/E2E/变异/coverage/import-linter）。

使用与验收：
- 本地与 CI 统一入口：`docker compose exec -T app sh -lc "sh tools/dev/dev.sh fast-check"`
- 未达阈值：仅编译变更 Python 文件，生成 compile.log；达阈值：逐文件 `pytest -q --maxfail=1` 与 `mypy --strict`，错误记录到日志不阻断。
- push：Fast Gate 非阻断；PR：完整质量闸门阻断合并；覆盖率与最小归档保留。
```

备注：上述内容仅为该章节快照，完整 README 请见项目根目录。
