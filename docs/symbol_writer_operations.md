# Symbol Writer 运行与调优指南

> 适用于 share_capital / index_daily / stock_fundamental / stock_technical / institutional_flow / stock 日线，以及后续所有走符号级写入的类型。

## 1. 配置与环境变量

所有参数默认定义在 `config/data_download_config.py` 的 `SYMBOL_WRITER_CONFIG` 中，可被下列环境变量覆盖（数值需 >0）：

| 环境变量 | 对应字段 | 说明 |
| --- | --- | --- |
| `SYMBOL_WRITER_WORKERS` / `CONCURRENT_WRITE_WORKERS` / `TUSHARE_WRITE_WORKERS` | `concurrent_workers` | 线程池大小，默认 4；建议不低于 CPU 核数的一半 |
| `SYMBOL_WRITER_FLUSH_BATCH_SIZE` | `flush_batch_size` | 单 symbol 缓冲行数，默认 500；过小会增加 IO，过大可能撑爆内存 |
| `SYMBOL_WRITER_MAX_QUEUE_FACTOR` | `max_queue_factor` | 队列容量 = worker * factor，默认 4；下载速度过快时可适当增大 |
| `SYMBOL_WRITER_FLUSH_INTERVAL` | `flush_interval_seconds` | 可选时间阈值，默认 0（禁用）；用于低频数据触发定时 flush |

> 调参建议：先通过 `SYMBOL_WRITER_WORKERS` 控制整体吞吐，再视 IO 压力调整 `flush_batch_size`。若仍出现“下载速度 > 写盘速度”，优先检查磁盘带宽，必要时降低下载并发。

## 2. 日期快照与临时目录管理

- 下载阶段统一落盘“日期版本文件”：
  - 路径：`trad_data/unified/raw/<parent>/daily/<YYYYMMDD>_<base>.csv`；
  - 由 `zservices.data.storage_paths_provider.build_raw_date_version_path()` 统一构造；
  - generic_tushare_adapter 在写入后会通过 MetadataManager 记录每个交易日的元数据。
- 符号文件统一由日期快照回放构建：
  - 路径：`trad_data/unified/raw/<parent>/symbol/<SYMBOL>_<base>.csv`；
  - 使用 `SymbolMerger` 或 `zservices.data.symbol_rebuild_service.rebuild_symbols_from_dates()` 完成聚合与原子写入。
- temp 目录仅用于下载过程中的按日缓冲：
  - 现行格式：`trad_data/unified/raw/<subdir>/temp/daily/<run>`；
  - 任务正常完成后会自动清理；一般无需人工干预。
- 历史说明：
  - 早期实现曾使用 `.../temp/symbols/<run>` 管线在下载阶段累积 symbol 级临时文件，fix-8 之后已废弃；
  - 如磁盘上仍存在历史遗留的 `temp/symbols` 目录，可视需要在维护窗口中清理。

若需要手动清理异常终止遗留的临时目录，可执行：

```powershell
Remove-Item -Force -Recurse trad_data\unified\raw\<subdir>\temp\daily\<run>
# 如发现历史遗留 temp\symbols 目录，可一并清理
Remove-Item -Force -Recurse trad_data\unified\raw\<subdir>\temp\symbols\<run>
```

（`<run>` 格式形如 `run_20251113...`）

- 日期快照回放（推荐方式）：
  - 使用 `scripts/rebuild_symbols_from_dates.py --data-type share_capital --start-date 20251110 --end-date 20251110` 从已有日期版本文件回放并重建符号文件；
  - 支持 `--symbols` 参数限制重建范围，底层由 `SymbolMerger` 保障列规范与原子替换。

## 3. 异常聚合与报警

- `SymbolWriteExecutor` 在 `close()` 时若有失败，会抛出 `SymbolWriterErrors`，并在日志中输出形如：

```
ERROR SymbolWriterErrors: stock symbol writes failed (3 errors); details=[('000001.SZ', '...'), ...]
```

- 监控落点：
  - 捕捉日志关键字 `SymbolWriterErrors`，触发报警（建议包含 data_type / 失败 symbol 列表）。
  - 下载协调器收到异常后会将该数据类型标记失败，UI 上可见；若连续多次失败，应检查日志中相应 symbol。

## 4. 运维常用操作

1. **重建某日符号文件**
   ```bash
   python scripts/rebuild_symbols_from_dates.py --data-type stock --start-date 20251111 --end-date 20251111
   ```
   可选 `--symbols 000001.SZ 000002.SZ` 限制重建范围。

2. **UI 上触发重建**
   - 数据管理页 -> “基于日期快照重建 symbol” -> 选择数据类型 / 日期 / 可选 symbol -> “开始重建”。

3. **查看/清理 temp 目录**
   ```powershell
   Get-ChildItem trad_data\unified\raw\stock\share_capital\temp -Recurse
   ```
   如需清理残留 run 目录，使用上文命令删除。

通过以上配置与流程，符号级写入与回放应能在不影响主流程的前提下迅速定位并修复问题。***
