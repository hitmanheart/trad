# Legacy 清债治理说明（SSOT）

- 本文件用于说明本仓库内 "legacy / shim / 向后兼容" 技术债的扫描与进度口径（事实来源）。
- 注意：本项目里 `adapter` 是常见架构命名，命中面极大；不能将所有 `adapter` 一概视为技术债。

## SSOT（事实来源）

- 扫描器（可复现）：`tools/checks/track_legacy_code.py`
- 进度报表（可提交）：`docs/legacy_code_progress.json`
- 关键词扫描（运行态/不提交）：`runtime_data/legacy_keyword_scan_last.json`
- 历史修复归档（已收口）：`docs/legacy/fix-legacy-2.md`（生成 2026-01-14，归档 2026-01-15）

## Active Shims（移除窗口清单）

- 当前未维护“手工移除窗口清单”；以 `docs/legacy/fix-legacy-2.md` 的最新批次记录与 `docs/legacy_code_progress.json` 为准。
- 原则：本仓库以“SSOT 收敛 + 删除迁移入口”为准则；thin shim 在完成引用清零后应直接删除。

## 已完成里程碑（清零删除 / SSOT 收敛）

- 佣金口径 SSOT：
  - 用户明确口径：万分之 1.2 = `0.00012`（注意不是 `0.0012`）
  - 纠错提交：`41c1d2eb2`（同步更新 config / contract / fee model / 测试）
- 配置入口 SSOT 收敛：
  - 清零删除 legacy `config.get_config`；新增 `config.unified_config_v2.get_raw_config_data()`（deepcopy）并统一使用 `get_config_value(...)`：`7179d4805`
  - 清零删除 `config.unified_config_v2.reload_config` 迁移期 shim（测试改为调用 `config_manager.reload_config()`）：`89ea03389`
- UDM patch 点收敛（EnvironmentDataPartitioner）：
  - 清零删除 `zcore.domain.environment_data_partitioner.get_unified_data_manager_factory` wrapper（patch 点收敛到 `zinfra.persistence.unified_data_manager_factory.get_unified_data_manager_factory`）：`6cb1ccdcd`
- 同名/双入口清零（避免脑裂开发）：
  - 删除 `zservices/orchestration/events`，统一入口到 `zservices.events`：`3472eeac1`
  - 删除 `zservices/orchestration/bootstrap`，统一入口到 `zservices.bootstrap`：`5f0c8d316`
  - 删除 `zservices/orchestration/commands`，统一入口到 `zservices.commands`：`5a08cfdab`
  - 删除 `zservices/orchestration` 包本体（残留 facade/session_manager）：`617f39cb4`
- 清零迁移期 thin shim：
  - 删除 `zinfra/config/unified_config_manager_v2.py`（SSOT 已收敛到 `config.unified_config_v2`）

- 批次清零（SSOT 收敛 + 删除迁移入口）：
  - Batch-125~134：清零删除“假能力/死文件/无人消费兼容入口”并修复同名风险
    - 删除 `zservices/jobs/data_update_service.py`（DataUpdateService 假能力）
    - 删除 `zservices/market_env/backtest_adapter.py`（未被消费的死文件）
    - 删除 `zinfra/config/market_env_config.py`（MarketEnvConfig 同名脑裂风险治理；canonical= `zcore.market_state.MarketEnvConfig`）
    - UnifiedDataManager 去除无人消费的迁移期 API/全局变量（减少噪音与误用）
    - MoE 持久化获取入口收敛（canonical= `get_moe_persistence_extension`）
    - 提交：`69236cafe`
  - Batch-136~137：zservices 清理多入口 + 补齐 dry_run 语义（避免测试/预演超时）
    - ValidationServiceFactory 清零删除等价 compat 方法（单入口：`create_default_service`）
    - `download_data(..., dry_run=True)` 提前返回（不创建任务、不下载、不做验证目录扫描）
    - 提交：`c1edeac38`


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
