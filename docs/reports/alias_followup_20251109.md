# Stage H / Stage I Follow-up — 2025-11-09

## Summary

> NOTE (2026-01-19): 本报告中提到的 scripts/fix_metadata_dates.py 已清零删除；后续维护应以 canonical SSOT 路径为准。

- Stage H 侧重盘点仍可能触发 `fund_data` 的脚本/工具，并为迁移窗口准备隔离与回滚材料。
- 阶段 I backlog 聚焦在彻底移除 alias（配置、接口、元数据文件），并给出可执行的下一步与阻塞项。
- 所有条目均已在本地核对（见文件和行号引用），方便负责人直接接手。

## Stage H Legacy Audit (Prep)
| Item | Scope | Evidence | Required Action | Owner | Target |
| --- | --- | --- | --- | --- | --- |
| Metadata maintenance scripts still emit `fund_data.meta` | `scripts/generate_fund_flow_metadata.py`, `scripts/fix_metadata_dates.py` | 写入 `trad_data/unified/metadata/fund_data.meta.json`（L111-L124、L170-L210） | 已完成（2025-11-09）：脚本仅生成 `fund_flow_bundle` 元数据/目录，并移除 alias 写入路径 | DataOps | ✅ |
| Legacy migration helpers under `scripts/tools` | `scripts/tools/migrate_metadata_fund_bundle.py`, `scripts/tools/migrate_unified_paths_phase_d.py` | 仍默认处理 `fund_data` 目录/文件 | 已完成（2025-11-09）：脚本迁至 `docs/legacy/tools` 归档，原位置改为停止执行的 stub 提示 | Infra Ops | ✅ |
| Obsolete handler left in DI graph | `zservices/data/handlers/migrated_fund_data_handler.py` | 无其他模块导入，但未标记 legacy | 已完成（2025-11-09）：删除 `migrated_fund_data_handler.py` 并更新批量脚本引用 | Data Services | ✅ |
| Duplicate metadata artifacts in repo | `trad_data/unified/metadata/fund_data.meta.json`, `e2e_verify_fund_data_*.json` | Canonical `fund_flow_bundle.meta.json` 已存在但 alias 文件仍在生成 | 已完成（2025-11-09）：删除 alias 元数据 / e2e 基线，仅保留 `fund_flow_bundle` 版本 | DataOps | ✅ |

## Stage I Cleanup Backlog
| Task | Impact | Files / Refs | Next Action | Owner & ETA | Blockers |
| --- | --- | --- | --- | --- | --- |
| Reject `fund_data` at API boundaries | 防止兼容代码自动回落 | `config/time_window_config.py:get_data_download_date_range` | 已完成（2025-11-09）：接口直接抛出 ValueError，阻断 alias | Platform | ✅ |
| Remove legacy download enums & unify to `share.types.DataType` | 避免数据类型口径分裂 | `zcore/interfaces/i_data_download_service.py`, `zinfra/interfaces/i_data_download_service.py`, `share/types/business/data_types.py` | 已完成（2026-02-02）：删除下载接口侧 `DataTypeEnum`；接口签名迁移到 `share.types.DataType`（并允许兼容 str/历史对象输入），通过 `share.types.normalize_data_type` 统一规范化 | Service Framework | ✅ |
| Remove legacy metadata files | 消除 alias 元数据及夹带的 e2e fixture | `trad_data/unified/metadata/fund_data.meta.json`, `e2e_verify_fund_data_*.json` | 已完成（2025-11-09）：alias 基线删除，仅保留 canonical JSON | DataOps | ✅ |
| Update maintenance scripts to canonical paths | 避免 CI / 手工脚本重新写入 alias | `scripts/generate_fund_flow_metadata.py`, `scripts/fix_metadata_dates.py`, `scripts/tools/migrate_metadata_fund_bundle.py` | 已完成（2025-11-09）：脚本输出改为 fund_flow_bundle，并添加 stub 提示 | DataOps | ✅ |
| Retire `MigratedFundDataHandler` implementation | 彻底移除旧 Handler 别名 | `zservices/data/handlers/migrated_fund_data_handler.py`, DI wiring | 已完成（2025-11-09）：删除实现并清理批处理引用 | Data Services | ✅ |
| Refresh alias scan baseline | 确保 CI 的 “Prevent new fund_data aliases” 使用最新结果 | `reports/alias_scan_20251108.txt`, `.github/workflows/ci.yml` | 已完成（2025-11-09）：重跑 `rg` 并更新基线文件 | Dev Infra | ✅ |

## Monitoring & Next Steps
- 本次已重新生成 `reports/alias_scan_20251108.txt`；后续若有新变更，仍需运行 `rg -n "fund_data" --glob '!docs/**' --glob '!**/*.md'` 以保持基线最新。
- `scripts/tools/migrate_metadata_fund_bundle.py` / `migrate_unified_paths_phase_d.py` 现在仅在 `docs/legacy/tools` 中保留源码，如需回放请直接调用归档版本。
- CI “Prevent new fund_data aliases” 步骤继续引用 `reports/alias_scan_20251108.txt`，任何差异将触发失败。
- 完成记录已同步 `alias_timeline.md`，本报告可复制到 `docs/legacy/alias_audit/` 作为 Stage H / I 收尾凭证。
