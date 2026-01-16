# Legacy 清债治理说明（SSOT）

- 本文件用于说明本仓库内 "legacy / shim / 向后兼容" 技术债的扫描与进度口径（事实来源）。
- 注意：本项目里 `adapter` 是常见架构命名，命中面极大；不能将所有 `adapter` 一概视为技术债。

## SSOT（事实来源）

- 扫描器（可复现）：`tools/checks/track_legacy_code.py`
- 进度报表（可提交）：`docs/legacy_code_progress.json`
- 关键词扫描（运行态/不提交）：`runtime_data/legacy_keyword_scan_last.json`
- 历史修复归档（已收口）：`docs/legacy/fix-legacy-2.md`（生成 2026-01-14，归档 2026-01-15）

## Active Shims（移除窗口清单）

- `zinfra/config/unified_config_manager_v2.py`
  - 当前状态：thin shim，仅委托到 `config.unified_config_v2`（SSOT）
  - 移除窗口：Batch-41 起保留；外部引用清零后删除（最终目标等同“直接清零删除”）
  - 验证命令（容器内）：
    - `python tools/checks/no_pyc_syntax_gate.py`
    - `ruff check --select E,F,B,I,UP .`
    - `mypy --strict .`

## 已完成里程碑（清零删除 / SSOT 收敛）

- 佣金口径 SSOT：
  - 用户明确口径：万分之 1.2 = `0.00012`（注意不是 `0.0012`）
  - 纠错提交：`41c1d2eb2`（同步更新 config / contract / fee model / 测试）
- 同名/双入口清零（避免脑裂开发）：
  - 删除 `zservices/orchestration/events`，统一入口到 `zservices.events`：`3472eeac1`
  - 删除 `zservices/orchestration/bootstrap`，统一入口到 `zservices.bootstrap`：`5f0c8d316`
  - 删除 `zservices/orchestration/commands`，统一入口到 `zservices.commands`：`5a08cfdab`


## 快速命令（容器内执行）

```bash
# 刷新进度报表（可提交）
python tools/checks/track_legacy_code.py --write-progress-json docs/legacy_code_progress.json

# 生成关键词扫描（用于下一轮选题；默认不提交）
python tools/checks/track_legacy_code.py --write-keyword-scan-json runtime_data/legacy_keyword_scan_last.json

# 仅输出 summary（stdout）
python tools/checks/track_legacy_code.py
```

## 解读建议（避免“假治理”）

- `docs/legacy_code_progress.json` 的 `total_findings` 是“模式/关键词命中”数量，不等同于“需要删除的文件数”。
- 清理优先级（推荐）：`dual_entry` > `silent_fallback` > `compat_shim` > `docs_only` > `unknown`。
- 任何“删除/清零”必须先做证据闭环：引用点扫描 + 最小验证命令 + 明确移除窗口。

## 最新状态

- 以 `docs/legacy_code_progress.json:metadata.generated_at` 为准。
