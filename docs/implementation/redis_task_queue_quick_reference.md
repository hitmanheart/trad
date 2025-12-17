# ⚠️ 【已废弃】Redis任务队列实施快速参考

**文档状态：** ❌ **已废弃**
**废弃日期：** 2025-11-06
**废弃原因：** Redis方案存在85%重复开发，技术选型不当

**替代方案：**
- ✅ 方案C：激活TaskQueueManager（MongoDB）
- 📄 实施文档：`FINAL_TASKQUEUE_ACTIVATION_PLAN.md`

**请勿使用！**

---

# 原快速参考内容（仅供参考）

---

## 原计划：Redis任务队列实施快速参考

**快速查阅版本** - 关键信息一页看全

---

## 📌 核心文件清单

### 新增文件（8个核心文件）

| # | 文件路径 | 行数 | 优先级 |
|---|---------|------|--------|
| 1 | `zinfra/redis/redis_client.py` | 200 | P0 |
| 2 | `zinfra/redis/redis_config.py` | 50 | P0 |
| 3 | `share/types/task_queue_types.py` | 150 | P0 |
| 4 | `zservices/queue/unified_task_queue.py` | 500 | P0 |
| 5 | `zservices/queue/task_executor.py` | 300 | P1 |
| 6 | `tests/unit/test_unified_task_queue.py` | 150 | P1 |
| 7 | `tests/integration/test_redis_task_queue_integration.py` | 200 | P1 |
| 8 | `scripts/ops/redis_task_queue_monitor.py` | 200 | P2 |

**总计：** 约1750行新代码

---

### 修改文件（2个核心文件）

| # | 文件路径 | 改动量 | 类型 |
|---|---------|--------|------|
| 1 | `zservices/jobs/data_update_scheduler.py` | 300行 | 重构 |
| 2 | `zui/pages/data_management_page_modules/simplified_download_tab.py` | 400行 | 重构 |

**总计：** 约700行改动

---

### 删除文件（6个文件）

| # | 文件路径 | 类型 |
|---|---------|------|
| 1 | `tests/unit/test_download_mixin.py` | 测试 |
| 2 | `tests/integration/test_async_download_handlers.py` | 测试 |
| 3 | `tools/dev/monitor_download_status.py` | 脚本 |
| 4 | `tools/analysis/snapshot_download_status.py` | 脚本 |
| 5 | `scripts/ops/query_download_progress.py` | 脚本 |
| 6 | `docs/summary/async_download_implementation_summary.md` | 文档 |
| 7 | `docs/implementation/async_download_complete_20251104.md` | 文档 |
| 8 | `docs/analysis/download_implementation_analysis_20251104.md` | 文档 |

**总计：** 8个文件（约900行）

---

## 🗺️ Redis数据结构速查

### Key命名规范

```
task:queue:pending          - 待执行任务队列（List）
task:queue:running          - 运行中任务集合（Set）
task:queue:completed        - 已完成任务集合（Sorted Set）
task:detail:{task_id}       - 任务详细信息（Hash）
task:global:is_downloading  - 全局下载标志（String）
```

### 任务详情Hash字段

```python
{
    "task_id": "uuid",
    "task_type": "初始数据下载",
    "data_types": ["stock", "stock_fundamental"],
    "status": "running",  # pending/running/completed/failed/cancelled
    "created_at": "2025-11-06T09:00:00",
    "started_at": "2025-11-06T09:00:01",
    "completed_at": null,
    "progress": 64,  # 0-100
    "current_step": "正在下载 stock_fundamental (64%)",
    "result": null,  # JSON encoded
    "error": null,
    "created_by": "ui"  # ui/scheduler
}
```

---

## 🔑 关键API速查

### UnifiedTaskQueue

```python
# 导入
from zservices.queue import UnifiedTaskQueue

# 获取实例
queue = UnifiedTaskQueue()

# 提交任务
task_id = queue.submit_task(
    task_type="初始数据下载",
    data_types=["stock_fundamental"],
    params={"years": 3.0},
    created_by="ui"
)

# 查询任务
task = queue.get_task(task_id)

# 更新进度
queue.update_task_progress(task_id, progress=50, current_step="下载中...")

# 更新状态
queue.update_task_status(task_id, TaskStatus.COMPLETED, result={...})

# 获取运行中任务
running = queue.get_running_tasks()

# 检查是否有下载
is_downloading = queue.is_downloading()

# 取消任务
queue.cancel_task(task_id)
```

---

## 🗑️ 必删代码速查

### 删除的函数（simplified_download_tab.py）

```python
❌ def init_download_state()              # Line 46-60
❌ def start_download()                   # Line 62-68
❌ def stop_download()                    # Line 71-77
❌ def request_stop_download()            # Line 80-82
❌ def is_downloading()                   # Line 85-87
❌ def process_pending_tasks()            # Line 93-153
❌ def check_download_completion()        # Line 156-325
```

### 删除的Session State变量

```python
❌ st.session_state["download_in_progress"]
❌ st.session_state["download_start_time"]
❌ st.session_state["download_type"]
❌ st.session_state["download_data_types"]
❌ st.session_state["stop_download_requested"]
❌ st.session_state["pending_download_task"]
❌ st.session_state["download_completed"]
❌ st.session_state["download_result"]
❌ st.session_state["download_error"]
```

### 删除的调度器代码（data_update_scheduler.py）

```python
❌ self._task_queue = deque()
❌ self._running_tasks = {}
❌ self._completed_tasks = deque()
```

---

## ✅ 验收命令速查

### 清理验收

```bash
# 检查Session State清理
grep -r "session_state\[\"download_" zui/
# 应该无输出

# 检查内存队列清理
grep -r "_task_queue = deque" zservices/
# 应该无输出

# 检查废弃函数清理
grep -r "process_pending_tasks" zui/
grep -r "check_download_completion" zui/
# 应该无输出
```

### 功能验收

```bash
# 检查Redis任务队列
docker compose exec redis redis-cli LLEN task:queue:pending

# 查看运行中任务
docker compose exec redis redis-cli SMEMBERS task:queue:running

# 查看任务详情
docker compose exec redis redis-cli HGETALL task:detail:{task_id}
```

### 测试验收

```bash
# 运行单元测试
pytest tests/unit/test_unified_task_queue.py -v
pytest tests/unit/test_task_executor.py -v

# 运行集成测试
pytest tests/integration/test_redis_task_queue_integration.py -v

# 测试覆盖率
pytest --cov=zservices/queue --cov-report=html
# 应该 > 80%

# 代码质量检查
ruff check --select E,F,B,I,UP
# 应该 0 error
```

---

## 📊 进度跟踪

### 每日进度

| 日期 | Phase | 完成度 | 检查点通过 | 备注 |
|------|-------|--------|-----------|------|
| Day 1 | Phase 1 | __% | ⏸️ | |
| Day 2-3 | Phase 2 | __% | ⏸️ | |
| Day 4 | Phase 3 | __% | ⏸️ | |
| Day 5-6 | Phase 4 | __% | ⏸️ | |
| Day 7 | Phase 5 | __% | ⏸️ | |
| Day 8 | Phase 6 | __% | ⏸️ | |

### 总体进度

- [ ] Phase 1: 基础设施准备（0/3个任务）
- [ ] Phase 2: 任务队列服务（0/3个任务）
- [ ] Phase 3: 后台调度器改造（0/2个任务）
- [ ] Phase 4: UI层改造（0/3个任务）
- [ ] Phase 5: 集成测试（0/3个任务）
- [ ] Phase 6: 清理和文档（0/4个任务）

**总进度：** 0/18 个主要任务

---

## 🚨 问题追踪

### 阻塞问题

| # | 问题描述 | 严重性 | 发现时间 | 解决时间 | 状态 |
|---|---------|--------|---------|---------|------|
| - | - | - | - | - | - |

### 技术决策

| # | 决策内容 | 理由 | 日期 |
|---|---------|------|------|
| - | - | - | - |

---

## 📞 常用命令

### Redis操作

```bash
# 进入Redis CLI
docker compose exec redis redis-cli

# 查看所有任务相关key
KEYS task:*

# 查看队列长度
LLEN task:queue:pending

# 查看运行中任务
SMEMBERS task:queue:running

# 查看任务详情
HGETALL task:detail:{task_id}

# 清空所有任务（谨慎使用）
FLUSHDB
```

### 监控命令

```bash
# 查看应用日志
docker compose logs app --tail 100 -f

# 查看Redis日志
docker compose logs redis --tail 100 -f

# 查看下载进度
docker compose exec app sh -lc "find trad_data/unified/raw/stock/fundamental -type f | wc -l"

# 监控文件变化
watch -n 5 'docker compose exec app sh -lc "find trad_data/unified/raw/stock/fundamental -type f -mmin -1 | wc -l"'
```

### 开发命令

```bash
# 运行测试
docker compose exec app sh -lc "pytest tests/unit/test_unified_task_queue.py -v"

# 代码检查
docker compose exec app sh -lc "ruff check --select E,F,B,I,UP zservices/queue/"

# 查看代码改动
git diff --stat
```

---

## 🎯 快速决策树

```
是否需要立即实施？
├─ 否 → 等待下载完成（推荐）
│       └─ 今天：准备工作
│       └─ 明天：开始实施
│
└─ 是 → 能否接受下载中断？
        ├─ 是 → 暂停实施恢复
        │       └─ 记录进度 → 实施 → 恢复
        │
        └─ 否 → 并行开发
                └─ 新分支开发 → 完成后合并
```

**推荐：选择"等待完成"（最简单、最安全）**

---

**文档版本：** v1.0
**创建日期：** 2025-11-06
**用途：** 快速参考和进度跟踪
