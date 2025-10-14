# 定时数据获取器使用指南

> 自动化数据获取系统
> 每日17:30执行，失败后自动重试

---

## 📋 功能特性

| 特性 | 说明 |
|------|------|
| **定时执行** | 每日17:30自动获取全市场数据 |
| **智能重试** | 失败后每30分钟重试一次 |
| **重试限制** | 每天最多重试5次 |
| **状态追踪** | 记录执行历史，避免重复执行 |
| **灵活运行** | 支持单次/守护进程/状态查询三种模式 |

---

## 🚀 快速开始

### 1. 查看当前状态

```bash
docker compose exec app sh -lc "python scripts/scheduled_data_fetcher.py --mode status"
```

**输出示例**:
```
============================================================
定时数据获取器状态
============================================================
日期: 2025-10-14
今日执行状态: ✅ 成功
重试次数: 1/5
上次尝试: 2025-10-14T17:30:15.123456
============================================================
```

### 2. 手动执行一次

```bash
docker compose exec app sh -lc "python scripts/scheduled_data_fetcher.py --mode once"
```

**说明**：
- 会检查是否应该执行（时间、是否已完成等）
- 如果不满足条件，会跳过并说明原因
- 适合测试和手动触发

### 3. 守护进程模式（推荐生产环境）

```bash
# 启动守护进程（每5分钟检查一次）
docker compose exec -d app sh -lc "python scripts/scheduled_data_fetcher.py --mode daemon"

# 或指定检查间隔
docker compose exec -d app sh -lc "python scripts/scheduled_data_fetcher.py --mode daemon --check-interval 10"
```

**说明**：
- 持续运行，定期检查是否需要执行
- 自动处理重试逻辑
- 适合24/7运行的生产环境

---

## ⚙️ 配置说明

配置文件：`config/data_update_schedule.json`

```json
{
  "daily_schedule": {
    "start_time": "17:30",              // 首次执行时间
    "retry_interval_minutes": 30,       // 重试间隔（分钟）
    "max_daily_retries": 5,             // 每天最多重试次数
    "timezone": "Asia/Shanghai",        // 时区
    "enabled": true                     // 是否启用
  }
}
```

**参数调整示例**：

```json
// 改为18:00执行，每小时重试，最多3次
{
  "daily_schedule": {
    "start_time": "18:00",
    "retry_interval_minutes": 60,
    "max_daily_retries": 3,
    "enabled": true
  }
}
```

---

## 📊 执行逻辑

### 时间线示例（17:30首次执行）

```
17:30 ──┬── ✅ 成功 → 今日完成，明天再执行
        │
        └── ❌ 失败
             ↓
18:00 ──────── 第1次重试
             ↓
             ├── ✅ 成功 → 今日完成
             │
             └── ❌ 失败
                  ↓
18:30 ──────────── 第2次重试
                  ↓
                  ... (最多重试5次)
```

### 判断逻辑

```python
是否执行？
├─ 调度器未启用 → ❌ 跳过
├─ 今天已成功 → ❌ 跳过
├─ 当前时间 < 17:30 → ❌ 跳过
├─ 距上次尝试 < 30分钟 → ❌ 跳过
├─ 重试次数 ≥ 5次 → ❌ 跳过
└─ 满足所有条件 → ✅ 执行
```

---

## 📁 状态文件

状态保存在：`runtime_data/scheduler_state.json`

**文件格式**：
```json
{
  "2025-10-14": {
    "success": true,
    "last_attempt": "2025-10-14T17:30:15.123456",
    "retry_count": 1
  },
  "2025-10-15": {
    "success": false,
    "last_attempt": "2025-10-15T18:00:10.654321",
    "retry_count": 2,
    "error": "成功率过低: 85.5%"
  }
}
```

**说明**：
- 自动保留最近7天的记录
- 成功后`success=true`，当天不再执行
- 记录每次尝试的时间和结果

---

## 🔄 集成到系统

### 方法1: Docker Compose 启动时自动运行

编辑 `docker-compose.yml`：

```yaml
services:
  app:
    # ... 其他配置 ...
    command: >
      sh -c "
        streamlit run dashboard.py --server.port=8501 &
        python scripts/scheduled_data_fetcher.py --mode daemon --check-interval 10
      "
```

### 方法2: Systemd 服务（Linux）

创建服务文件 `/etc/systemd/system/trad-scheduler.service`：

```ini
[Unit]
Description=Trading Data Scheduler
After=docker.service
Requires=docker.service

[Service]
Type=simple
Restart=always
RestartSec=10
ExecStart=/usr/bin/docker compose -f /path/to/trad/docker-compose.yml exec -T app python scripts/scheduled_data_fetcher.py --mode daemon

[Install]
WantedBy=multi-user.target
```

启用服务：
```bash
sudo systemctl enable trad-scheduler
sudo systemctl start trad-scheduler
sudo systemctl status trad-scheduler
```

### 方法3: Crontab（最简单）

```bash
# 编辑crontab
crontab -e

# 添加以下行（每5分钟检查一次）
*/5 * * * * cd /path/to/trad && docker compose exec -T app python scripts/scheduled_data_fetcher.py --mode once >> /tmp/trad-scheduler.log 2>&1
```

---

## 🧪 测试指南

### 1. 模拟时间测试

```bash
# 修改配置为当前时间后5分钟
# 例如现在14:25，设置为14:30

# 等待5分钟后查看状态
docker compose exec app sh -lc "python scripts/scheduled_data_fetcher.py --mode status"
```

### 2. 强制执行测试

```bash
# 删除状态文件，模拟首次运行
docker compose exec app sh -lc "rm -f runtime_data/scheduler_state.json"

# 手动执行
docker compose exec app sh -lc "python scripts/scheduled_data_fetcher.py --mode once"
```

### 3. 重试逻辑测试

```bash
# 1. 查看当前状态
docker compose exec app sh -lc "python scripts/scheduled_data_fetcher.py --mode status"

# 2. 如果上次失败，等待30分钟后会自动重试
# 或手动触发
docker compose exec app sh -lc "python scripts/scheduled_data_fetcher.py --mode once"
```

---

## 📈 监控和告警

### 查看执行日志

```bash
# 容器日志
docker compose logs -f app | grep "ScheduledDataFetcher"

# 如果使用文件重定向
tail -f /tmp/trad-scheduler.log
```

### 检查执行状态

```bash
# 定期检查（可加入监控脚本）
STATUS=$(docker compose exec -T app python scripts/scheduled_data_fetcher.py --mode status)
echo "$STATUS"

# 如果包含 "未成功"，发送告警
if echo "$STATUS" | grep -q "未成功"; then
    # 发送告警通知
    echo "数据获取失败！" | mail -s "Alert" admin@example.com
fi
```

---

## 🔧 故障排查

### 问题1: 一直显示"未到首次执行时间"

**原因**: 当前时间早于17:30

**解决**:
- 等待到17:30后自动执行
- 或修改配置`start_time`为当前时间之后

### 问题2: 显示"今天已成功执行"但实际未完成

**原因**: 状态文件记录有误

**解决**:
```bash
# 删除今天的状态记录
docker compose exec app sh -lc "python -c \"
import json
from pathlib import Path
from datetime import datetime

state_file = Path('runtime_data/scheduler_state.json')
if state_file.exists():
    with open(state_file) as f:
        state = json.load(f)
    today = datetime.now().strftime('%Y-%m-%d')
    if today in state:
        del state[today]
    with open(state_file, 'w') as f:
        json.dump(state, f, indent=2)
    print('状态已清除')
\""
```

### 问题3: 重试次数用完但仍需执行

**原因**: 当天重试次数已达上限(5次)

**解决**:
- 等待第二天自动重置
- 或增加`max_daily_retries`配置
- 或清除状态文件手动重试

### 问题4: 守护进程模式CPU占用高

**原因**: 检查间隔太短

**解决**:
```bash
# 增加检查间隔到15分钟
docker compose exec -d app sh -lc "python scripts/scheduled_data_fetcher.py --mode daemon --check-interval 15"
```

---

## 📝 最佳实践

1. **生产环境推荐配置**:
   ```json
   {
     "start_time": "17:30",
     "retry_interval_minutes": 30,
     "max_daily_retries": 5
   }
   ```

2. **监控建议**:
   - 每天早上检查前一天的执行状态
   - 设置告警：如果重试次数>3次

3. **日志管理**:
   - 定期清理旧日志文件
   - 保留最近30天的执行记录

4. **备份策略**:
   - 定期备份`runtime_data/scheduler_state.json`
   - 在修改配置前备份

---

## 🎯 与手动执行对比

| 对比项 | 手动执行 | 定时调度器 |
|-------|---------|-----------|
| 执行时机 | 人工触发 | 自动定时 ✅ |
| 失败重试 | 需手动 | 自动重试 ✅ |
| 重复执行 | 可能重复 | 智能避免 ✅ |
| 记录追踪 | 无 | 完整日志 ✅ |
| 运维成本 | 高 | 低 ✅ |

---

## 📚 相关文档

- [智能数据调度器](../scripts/smart_data_scheduler.py) - 底层数据获取实现
- [配置文件](../../config/data_update_schedule.json) - 调度配置
- [P0完成总结](./P0_COMPLETION_SUMMARY.md) - 项目进度

---

*文档更新时间: 2025-10-14*
*版本: 1.0.0*
