# 定时数据获取器 - 快速上手

> 每日17:30自动获取全市场数据，失败自动重试

---

## 🚀 5分钟快速上手

### 1. 查看当前状态

```bash
docker compose exec app sh -lc "python scripts/scheduled_data_fetcher.py --mode status"
```

### 2. 启动自动调度（推荐）

```bash
# 启动守护进程，自动在17:30执行
docker compose exec -d app sh -lc "python scripts/scheduled_data_fetcher.py --mode daemon"
```

完成！系统会在每天17:30自动获取数据。

---

## ⚙️ 调度配置

**当前配置** (`config/data_update_schedule.json`):

| 配置项 | 值 | 说明 |
|--------|---|------|
| 执行时间 | **17:30** | 每日首次执行时间 |
| 重试间隔 | **30分钟** | 失败后的重试间隔 |
| 最大重试 | **5次/天** | 每天最多重试次数 |

**执行时间线**:
```
17:30 → 首次执行
18:00 → 第1次重试（如需要）
18:30 → 第2次重试（如需要）
19:00 → 第3次重试（如需要）
19:30 → 第4次重试（如需要）
20:00 → 第5次重试（如需要）
```

---

## 📊 执行效果

### 正常情况
```
17:30 ─── ✅ 数据获取成功
          └─ 今日完成，明天17:30再执行
```

### 失败重试
```
17:30 ─── ❌ 失败（网络问题）
          ↓
18:00 ─── ❌ 失败（API限流）
          ↓
18:30 ─── ✅ 成功
          └─ 今日完成
```

---

## 🛠️ 常用命令

```bash
# 查看状态
docker compose exec app sh -lc "python scripts/scheduled_data_fetcher.py --mode status"

# 手动执行一次（会检查是否应该执行）
docker compose exec app sh -lc "python scripts/scheduled_data_fetcher.py --mode once"

# 启动守护进程（后台持续运行）
docker compose exec -d app sh -lc "python scripts/scheduled_data_fetcher.py --mode daemon"

# 测试调度逻辑
docker compose exec app sh -lc "python scripts/test_scheduler_timing.py"
```

---

## 🔧 自定义配置

编辑 `config/data_update_schedule.json`:

```json
{
  "daily_schedule": {
    "start_time": "17:30",              // 改为 "18:00" 延后执行
    "retry_interval_minutes": 30,       // 改为 60 增加重试间隔
    "max_daily_retries": 5,             // 改为 3 减少重试次数
    "enabled": true                     // 改为 false 禁用调度
  }
}
```

修改后无需重启，下次执行时自动生效。

---

## 📝 完整文档

详细文档：[SCHEDULER_USAGE_GUIDE.md](./SCHEDULER_USAGE_GUIDE.md)

包含：
- 详细配置说明
- 集成到系统（Docker Compose/Systemd/Crontab）
- 监控和告警
- 故障排查
- 最佳实践

---

## ✅ 验收标准

- [x] 每日17:30自动执行
- [x] 失败后自动重试（30分钟间隔）
- [x] 最多重试5次
- [x] 成功后不重复执行
- [x] 状态持久化和查询
- [x] 三种运行模式
- [x] 完整文档

---

*快速上手指南 v1.0 | 2025-10-14*
