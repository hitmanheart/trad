# 数据调度体系迁移指南

**状态**: ✅ 已完成
**日期**: 2025-10-14
**变更类型**: 架构规范化

---

## 📋 背景

原有项目中存在多个"调度器"，职责混乱：
- `scripts/smart_data_scheduler.py` - 实际是批量下载工具，非调度器
- `zservices/jobs/data_update_scheduler.py` - 真正的定时调度器

这导致概念混淆和维护困难。

---

## ✅ 新架构

### 统一调度体系

**唯一调度器**: `DataUpdateScheduler` (`zservices/jobs/data_update_scheduler.py`)

#### 职责范围:
- ✅ 定时数据更新任务（股价、基本面、新闻等）
- ✅ 任务优先级队列管理
- ✅ 任务重试机制
- ✅ 状态监控和历史记录
- ✅ 支持定时任务和手动触发

#### 支持的任务类型:
```python
class DataUpdateTaskType(Enum):
    SHARE_CAPITAL = "share_capital_update"      # 股本数据
    DAILY_BASIC = "daily_basic_update"          # 基本面数据
    STOCK_PRICE = "stock_price_update"          # 股价数据
    NEWS_DATA = "news_data_update"              # 新闻数据
    POLICY_DATA = "policy_data_update"          # 政策数据
    FUNDAMENTAL_DATA = "fundamental_data_update" # 财务数据
```

#### 默认调度配置:
```python
{
    "share_capital_update": "0 7 * * *",      # 每日7点
    "daily_basic_update": "0 18 * * 1-5",     # 工作日18点
    "stock_price_update": "0 16 * * 1-5",     # 工作日16点（收盘后）
    "news_data_update": "0 */6 * * *",        # 每6小时
}
```

---

## 🚫 废弃组件

### SmartDataScheduler (scripts/smart_data_scheduler.py)

**废弃原因**:
1. ❌ 命名误导：不是"调度器"，只是批量下载工具
2. ❌ 职责重复：功能已被DataOperationService覆盖
3. ❌ 维护成本：独立脚本，与主系统脱节

**替代方案**:

| 原功能 | 新方案 | 使用方式 |
|--------|--------|----------|
| 批量下载股票数据 | DataOperationService | `DataOperationService().trigger_unified_download()` |
| 定时数据更新 | DataUpdateScheduler | 自动调度，无需手动 |
| API频率管理 | TushareLoader | 自动管理，透明化 |

---

## 🔄 迁移步骤

### 1. 原SmartDataScheduler用户

**场景A: 手动批量下载**

原方式:
```bash
docker compose exec app sh -lc "python scripts/smart_data_scheduler.py"
```

新方式:
```bash
# 使用DataOperationService
docker compose exec app sh -lc "python -c '
from zservices.data.data_operation_service import DataOperationService
from zinfra.config.config_manager import ConfigManager
service = DataOperationService(ConfigManager())
service.trigger_unified_download(dry_run=False)
'"
```

**场景B: 定时自动更新**

原方式:
```python
# 不支持，需要手动cron配置
```

新方式:
```python
# DataUpdateScheduler自动调度，无需配置
# 服务启动时自动运行
```

### 2. 开发者集成

**添加新的数据更新任务**

```python
from zservices.jobs.data_update_scheduler import (
    DataUpdateScheduler,
    DataUpdateTaskType,
    TaskPriority
)

scheduler = DataUpdateScheduler()

# 添加定时任务
task_id = scheduler.add_data_update_task(
    task_type=DataUpdateTaskType.STOCK_PRICE,
    priority=TaskPriority.HIGH,
    metadata={"symbols": ["000001.SZ", "600000.SH"]}
)

# 启动调度器
scheduler.start_scheduler()
```

**手动触发任务**

```python
# 方式1: 通过DataUpdateScheduler
scheduler.trigger_manual_update(
    task_type=DataUpdateTaskType.DAILY_BASIC,
    metadata={"update_type": "manual"}
)

# 方式2: 通过DataOperationService（推荐）
from zservices.data.data_operation_service import DataOperationService
service = DataOperationService(ConfigManager())
service.trigger_unified_download(dry_run=False)
```

---

## 📊 对比表

| 特性 | SmartDataScheduler (废弃) | DataUpdateScheduler (新) |
|------|---------------------------|--------------------------|
| **定时调度** | ❌ 不支持 | ✅ 支持Cron表达式 |
| **任务优先级** | ❌ 不支持 | ✅ 4级优先级 |
| **任务重试** | ❌ 手动重试 | ✅ 自动重试机制 |
| **历史记录** | ⚠️ 仅JSON文件 | ✅ 结构化存储+查询 |
| **状态监控** | ⚠️ 日志输出 | ✅ get_status() API |
| **集成度** | ❌ 独立脚本 | ✅ 统一服务架构 |
| **API频率管理** | ✅ 手动管理 | ✅ 自动管理 |
| **错误恢复** | ⚠️ 断点续传 | ✅ 重试+降级 |

---

## 🔧 常见问题

### Q1: SmartDataScheduler的API频率管理怎么办？

**A**: 已集成到TushareLoader中，自动管理，无需手动处理。

```python
# TushareLoader内部自动管理频率
loader = TushareLoader(config)
loader.load_stock_daily(symbol, start, end)  # 自动等待频率限制
```

### Q2: 如何查看DataUpdateScheduler的运行状态？

**A**: 使用get_status()方法

```python
scheduler = DataUpdateScheduler()
status = scheduler.get_status()

# 输出:
{
    "scheduler_running": True,
    "running_task_count": 2,
    "total_queued_tasks": 5,
    "queue_status": {
        "emergency": 0,
        "high": 1,
        "normal": 3,
        "low": 1
    },
    "running_tasks": ["task_id_1", "task_id_2"],
    "completed_tasks": 120
}
```

### Q3: 如何查看任务历史？

**A**: 使用get_task_history()方法

```python
# 查看最近7天的所有任务
history = scheduler.get_task_history(days=7)

# 查看特定类型任务
history = scheduler.get_task_history(
    task_type=DataUpdateTaskType.STOCK_PRICE,
    days=30
)
```

### Q4: OpponentAnalyzer需要定时任务吗？

**A**: ❌ 不需要。OpponentAnalyzer是被动调用组件：
- 在选股时：`StockSelector` → `OpponentAnalyzer.analyze()`
- 在持仓监控时：`StrategyArbiter` → `OpponentAnalyzer.analyze()`
- 分析结果存储在MongoDB的`opponent_analysis`集合

### Q5: 如何自定义调度时间？

**A**: 在初始化时传入schedule_config

```python
from zservices.jobs.data_update_scheduler import DataUpdateSchedulerConfig

config = DataUpdateSchedulerConfig(
    schedule_config={
        "stock_price_update": "0 15 * * 1-5",  # 工作日15点
        "news_data_update": "0 */4 * * *",      # 每4小时
    }
)

scheduler = DataUpdateScheduler(config)
```

---

## 📝 检查清单

迁移完成前，请确认：

- [ ] 所有依赖SmartDataScheduler的脚本已更新
- [ ] Cron任务已迁移到DataUpdateScheduler
- [ ] 文档中的示例已更新
- [ ] 测试覆盖新的调度逻辑
- [ ] SmartDataScheduler标记为deprecated

---

## 🎯 下一步行动

### 立即（已完成）:
- ✅ SmartDataScheduler标记为deprecated
- ✅ 添加deprecation警告
- ✅ 创建迁移文档

### 短期（1-2周）:
- [ ] 更新所有引用SmartDataScheduler的文档
- [ ] 添加DataUpdateScheduler的Web管理界面
- [ ] 完善任务监控和告警

### 长期（1-2月）:
- [ ] 删除SmartDataScheduler代码
- [ ] 迁移所有历史脚本
- [ ] 统一调度API文档

---

## 📚 相关文档

- DataUpdateScheduler源码: `zservices/jobs/data_update_scheduler.py`
- DataOperationService文档: `docs/DATA_OPERATION_SERVICE.md`
- 调度器测试: `tests/zservices/jobs/test_data_update_scheduler.py`

---

## 📞 支持

如有疑问，请查阅：
- 实现跟踪: `docs/wanshan-20251014/IMPLEMENTATION_TRACKING.md`
- 架构决策: `docs/wanshan-20251014/FINAL_ARCHITECTURE_DECISION.md`
