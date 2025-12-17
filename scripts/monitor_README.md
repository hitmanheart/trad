# 下载监控脚本使用说明（规划：统一入口）

## 当前脚本（唯一入口：`monitor_download_realtime.py`）
- `scripts/monitor_download_realtime.py`：实时监控下载进度（包含机构流摘要等）—唯一保留入口。

> 其余监控脚本已删除，避免多入口维护；如需“简易/进度”模式，可在此脚本内增加开关参数。

## 快速使用
### 简易监控（无参数）
```bash
docker compose exec app sh -lc "python scripts/monitor_download_realtime.py"
```

### 实时监控（示例）
```bash
docker compose exec app sh -lc "python scripts/monitor_download_realtime.py --help"
```

## 规划（后续可执行）
- 确认实际使用的参数/调用方，保留 1~2 个脚本为权威入口，其余标记 deprecated 并删除。
- 在 README 或此文件中收敛统一入口和示例，减少重复维护。
