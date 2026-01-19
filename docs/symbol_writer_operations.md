# Symbol-based 写盘与文件布局指南（更新版）

> NOTE (2026-01-19): 本文曾引用 `scripts/rebuild_symbols_from_dates.py` / `SymbolMerger` 等能力；
> 这些入口在仓库内不存在或已清零删除。为避免“假能力/假入口”，本文已按当前代码现状重写。

## 1. 当前真实落盘语义（以代码为准）

- 统一写盘入口在下载核心：
  - `zservices/data/core/unified_download_core.py`（方法 `_save_data`）
- 存储模式由元数据管理器决定（按数据类型）：
  - `zservices/data/core/metadata_manager.py`（内部 `_get_storage_mode`）

### 1.1 四种存储模式（概览）

- `symbol_based`
  - 文件形态：`<subdir>/{symbol}_<suffix>.csv`
  - 行为：若文件已存在，则会进行增量合并（避免覆盖导致历史裁剪）。
- `date_based`
  - 文件形态：`<subdir>/{trade_date}_<suffix>.csv`
  - 行为：按交易日落盘。
- `global_versioned`
  - 文件形态：`<subdir>/stock_basic_<YYYYMMDD>.csv`（示例）
- `event_based`
  - 文件形态：`<subdir>/{symbol}_<suffix>.csv`（按事件/标的落盘）

## 2. 运维：如何“重建/修复”数据与元数据

### 2.1 元数据重建（推荐）

- 目标：当元数据（例如日期范围/文件列表）异常时，通过重新扫描 + 导出恢复。
- canonical 工具：
  - `tools/dev/rebuild_metadata.py`

用法（容器内）：
```sh
docker compose exec -T app sh -lc "cd /app && python tools/dev/rebuild_metadata.py"
```

### 2.2 数据补齐/重拉（推荐）

- 若需要补齐缺口或重拉一段数据，优先走统一入口（无 scripts）：
  - `zservices/jobs/unified_data_download_job.execute_daily_data_update()`
- 说明：该入口会做缺口分析，并在下载后触发元数据刷新。

## 3. temp 目录清理（仅在异常终止后）

- 如发现下载过程遗留的临时目录，可在维护窗口清理：
  - `trad_data/unified/raw/**/temp/**`

（注意：删除 temp 目录不应删除 `raw/` 的正式数据文件；如不确定请先备份。）
