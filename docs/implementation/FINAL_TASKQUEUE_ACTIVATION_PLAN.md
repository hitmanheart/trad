# TaskQueueManager激活方案（最终版）

**方案名称：** 激活现有TaskQueueManager，统一任务管理
**实施周期：** 3-5天
**核心原则：** 最大复用，最小改动，零重复，完美融合
**方案状态：** ✅ 基于完整调研，稳妥可行

---

## 📋 目录

1. [调研结论](#调研结论)
2. [方案设计](#方案设计)
3. [详细改动清单](#详细改动清单)
4. [实施步骤](#实施步骤)
5. [验收标准](#验收标准)
6. [风险控制](#风险控制)

---

## 🎯 调研结论

### 现状总结

**系统当前有3个状态系统：**

1. **Session State**（Streamlit内存）
   - 用途：UI层临时状态
   - 状态：✅ 使用中
   - 问题：❌ 不持久化，会话级别

2. **DownloadStatusManager**（SQLite）
   - 用途：下载历史记录
   - 状态：✅ 使用中
   - 职责：记录最终结果，不管理进度

3. **TaskQueueManager**（MongoDB）
   - 用途：任务队列
   - 状态：❌ **从未被使用**（MongoDB中无collection）
   - 质量：✅ 代码完整，API规范

**关键发现：**
- ✅ TaskQueueManager是优质但未启用的代码
- ❌ 不需要重新开发
- ✅ 只需激活并集成到UI

---

## 🏗️ 方案设计

### 目标架构

```
┌─────────────┐
│   UI层      │ ────┐
└─────────────┘     │
                    ↓ 读写
              ┌──────────────┐
              │ TaskQueue    │
              │ Manager      │
              │ (MongoDB)    │
              └──────────────┘
                    ↑ 读写
┌─────────────┐     │
│ 后台调度器  │ ────┘
└─────────────┘

              ┌──────────────┐
              │ Download     │
              │ Status       │
              │ Manager      │
              │ (SQLite)     │ ← 仅记录历史
              └──────────────┘

单一真相源 + 历史记录分离
```

### 设计原则

1. **复用优先** - 激活TaskQueueManager，不重新开发
2. **职责分离** - 任务队列 vs 历史记录
3. **最小改动** - 净删除330行代码
4. **向后兼容** - 现有脚本无需修改
5. **技术统一** - MongoDB（不引入Redis任务队列）

---

## 📂 详细改动清单

### 改动汇总

| 类别 | 新增 | 删除 | 修改 | 净变化 |
|------|------|------|------|--------|
| **代码行数** | 170行 | 500行 | 150行 | **-330行** |
| **文件数量** | 1个测试 | 2个测试+3个文档 | 2个核心文件 | -4个 |

---

### 改动1: 增强TaskQueueManager（40行新代码）

**文件：** `zservices/jobs/task_queue_manager.py`

**新增方法1：** is_downloading() (15行)
```python
def is_downloading(self) -> bool:
    """检查是否有任务在运行

    Returns:
        bool: 是否有运行中的任务
    """
    try:
        count = self.tasks.count_documents({"status": "running"})
        return count > 0
    except Exception as e:
        logger.error(f"检查下载状态失败: {e}")
        return False
```

**新增方法2：** cancel_task() (25行)
```python
def cancel_task(self, task_id: str) -> bool:
    """取消任务

    Args:
        task_id: 任务ID

    Returns:
        bool: 是否取消成功
    """
    try:
        from bson import ObjectId
        result = self.tasks.update_one(
            {"_id": ObjectId(task_id), "status": {"$in": ["pending", "running"]}},
            {"$set": {
                "status": "cancelled",
                "completed_at": datetime.now(),
                "current_step": "用户已取消"
            }}
        )
        if result.modified_count > 0:
            logger.info(f"任务已取消: {task_id}")
            return True
        return False
    except Exception as e:
        logger.error(f"取消任务失败: {e}")
        return False
```

**验收：**
- [ ] 方法实现完成
- [ ] 添加单元测试
- [ ] 测试通过

---

### 改动2: UI集成TaskQueueManager（净删除~300行）

**文件：** `zui/pages/data_management_page_modules/simplified_download_tab.py`

#### Step 1: 添加导入（1行新增）

```python
# Line ~14
from zservices.jobs.task_queue_manager import get_task_queue_manager
```

#### Step 2: 删除Session State函数（400行删除）

**删除的函数：**
```python
❌ Line 46-60:   init_download_state()
❌ Line 62-68:   start_download()
❌ Line 71-77:   stop_download()
❌ Line 80-82:   request_stop_download()
❌ Line 85-87:   is_downloading()
❌ Line 93-153:  process_pending_tasks()（含threading.Thread逻辑）
❌ Line 156-325: check_download_completion()
```

**删除方式：** 直接删除整个函数块

#### Step 3: 新增TaskQueueManager辅助函数（10行）

```python
@st.cache_resource
def get_task_manager():
    """获取任务队列管理器（单例）"""
    return get_task_queue_manager()
```

#### Step 4: 修改按钮处理逻辑（90行新代码）

**按钮1：手动触发当日更新**

```python
# 旧代码（删除）
if st.button(...):
    st.session_state["pending_download_task"] = {...}
    st.rerun()

# 新代码
if st.button("手动触发当日更新", disabled=get_task_manager().is_downloading()):
    task_manager = get_task_manager()
    all_data_types = DAILY_UPDATE_DATA_TYPES + MONTHLY_UPDATE_DATA_TYPES + QUARTERLY_UPDATE_DATA_TYPES
    task_id = task_manager.create_task(
        task_type="daily_update",
        metadata={
            "data_types": [dt.value for dt in all_data_types],
            "trigger": "manual",
            "date": datetime.now().strftime('%Y-%m-%d')
        }
    )
    st.success(f"✅ 任务已提交：{task_id[:8]}...")
    st.rerun()
```

**按钮2：初始数据下载**

```python
# 旧代码（删除）
if st.button(...):
    st.session_state["pending_download_task"] = {...}
    st.rerun()

# 新代码
if st.button("开始下载", disabled=get_task_manager().is_downloading()):
    task_manager = get_task_manager()
    task_id = task_manager.create_task(
        task_type="initial_download",
        metadata={
            "data_types": [dt.value for dt in selected_data_types],
            "years": years
        }
    )
    st.success(f"✅ 任务已提交：{task_id[:8]}...\n将在后台执行")
    st.rerun()
```

#### Step 5: 重写进度显示逻辑（60行新代码）

```python
def render_download_progress():
    """显示下载进度（基于TaskQueueManager）"""
    task_manager = get_task_manager()
    running_tasks = task_manager.get_running_tasks()

    if not running_tasks:
        return

    st.markdown("---")
    st.subheader("📊 下载进度")

    for task in running_tasks:
        with st.container():
            col1, col2 = st.columns([3, 1])

            with col1:
                task_type_name = {
                    "daily_update": "当日数据更新",
                    "initial_download": "初始数据下载",
                    "gap_fill": "补充缺失数据"
                }.get(task['task_type'], task['task_type'])

                st.info(f"⏳ {task_type_name} 进行中...")

                progress = task.get('progress', 0)
                st.progress(progress / 100.0)

                current_step = task.get('current_step', '正在处理...')
                st.caption(f"📍 {current_step}")

                # 显示任务详情
                metadata = task.get('metadata', {})
                if 'data_types' in metadata:
                    data_types_str = ', '.join(metadata['data_types'][:5])
                    if len(metadata['data_types']) > 5:
                        data_types_str += f" ... (共{len(metadata['data_types'])}种)"
                    st.caption(f"数据类型: {data_types_str}")

                # 显示开始时间和预估剩余时间
                started_at = task.get('started_at')
                if started_at:
                    from datetime import datetime
                    elapsed = (datetime.now() - started_at).total_seconds() / 60
                    st.caption(f"已运行: {elapsed:.1f} 分钟")

            with col2:
                # 停止按钮
                if st.button("🛑 停止", key=f"stop_task_{task['_id']}", type="secondary"):
                    if task_manager.cancel_task(task['_id']):
                        st.warning("⚠️ 任务已取消")
                        st.rerun()
                    else:
                        st.error("取消失败")

    # 自动刷新（每10秒）
    time.sleep(0.1)  # 避免过快刷新
    import time
    current_time = time.time()
    last_refresh = st.session_state.get("last_progress_refresh", 0)
    if current_time - last_refresh >= 10:
        st.session_state["last_progress_refresh"] = current_time
        st.rerun()

    st.markdown("---")
```

#### Step 6: 修改render_simplified_download_tab()入口（删除3行）

```python
def render_simplified_download_tab() -> None:
    """渲染简化的数据下载标签页"""
    # 删除
    ❌ init_download_state()
    ❌ process_pending_tasks()
    ❌ check_download_completion()

    st.subheader("📥 数据下载管理")

    # 显示进度（修改后）
    render_download_progress()  # ✅ 保留，但已重写

    # ... 其余代码保持不变
```

**净效果：**
- 新增：~100行
- 删除：~400行
- **净删除：~300行**

---

### 改动3: 调度器统一使用TaskQueueManager（~100行改动）

**文件：** `zservices/jobs/data_update_scheduler.py`

#### Step 1: 删除内存队列初始化（20行删除）

```python
class DataUpdateScheduler:
    def __init__(self, config):
        # ... 其他代码 ...

        # 删除
        ❌ self.task_queues = {
            TaskPriority.EMERGENCY: deque(),
            TaskPriority.HIGH: deque(),
            TaskPriority.NORMAL: deque(),
            TaskPriority.LOW: deque(),
        }
        ❌ self.running_tasks: dict[str, DataUpdateTask] = {}
        ❌ self.completed_tasks: dict[str, DataUpdateTask] = {}

        # 保留（已经在用）
        ✅ from zservices.jobs.task_queue_manager import get_task_queue_manager
        ✅ # （在方法中调用，无需初始化）
```

#### Step 2: 修改add_data_update_task()（50行改动）

```python
def add_data_update_task(
    self,
    task_type: DataUpdateTaskType,
    priority: TaskPriority = TaskPriority.NORMAL,
    metadata: dict | None = None,
    depends_on: list[str] | None = None
) -> str:
    """添加数据更新任务（统一到TaskQueueManager）"""

    # 旧代码（删除）
    ❌ task = DataUpdateTask(
        task_id=str(uuid.uuid4()),
        task_type=task_type,
        priority=priority,
        ...
    )
    ❌ self.task_queues[priority].append(task)

    # 新代码
    ✅ task_manager = get_task_queue_manager()
    ✅ task_id = task_manager.create_task(
        task_type=task_type.value,
        metadata={
            "priority": priority.value,
            "depends_on": depends_on or [],
            "metadata": metadata or {},
            "created_by": "scheduler"
        }
    )
    ✅ logger.info(f"调度器添加任务到MongoDB: {task_id}, 类型: {task_type.value}")
    ✅ return task_id
```

#### Step 3: 修改_process_queues()（50行改动）

**当前逻辑已经优先检查MongoDB，只需删除内存队列fallback：**

```python
def _process_queues(self):
    """处理任务队列"""
    with self.lock:
        # 当前已有（保留）
        ✅ task_manager = get_task_queue_manager()
        ✅ mongodb_task = task_manager.get_pending_task()
        ✅ if mongodb_task:
            # 执行MongoDB任务...

        # 删除（fallback到内存队列的逻辑）
        ❌ if not task:
            for priority in [EMERGENCY, HIGH, NORMAL, LOW]:
                if self.task_queues[priority]:
                    task = self.task_queues[priority].popleft()
                    break
```

**简化后的逻辑：**
```python
def _process_queues(self):
    """处理任务队列（仅从MongoDB）"""
    with self.lock:
        try:
            task_manager = get_task_queue_manager()
            mongodb_task = task_manager.get_pending_task()

            if mongodb_task:
                logger.info(f"发现待处理任务: {mongodb_task['_id']}")

                # 转换为DataUpdateTask并执行
                task = self._convert_mongodb_task(mongodb_task)

                # 标记为running
                task_manager.update_task_status(
                    task_id=mongodb_task["_id"],
                    status="running",
                    progress=0,
                    current_step="开始执行"
                )

                # 提交到线程池执行
                future = self.executor.submit(
                    self._execute_data_update_task,
                    task,
                    mongodb_task["_id"]  # 传递task_id
                )
                future.add_done_callback(
                    lambda f: self._task_completed(task, f, mongodb_task["_id"])
                )
        except Exception as e:
            logger.error(f"处理任务队列失败: {e}")
```

**净效果：**
- 删除：~100行（内存队列逻辑）
- 修改：~50行（统一到MongoDB）
- **代码更简洁**

---

### 改动4: 下载服务增强任务ID传递（30行）

**文件：** `zservices/data/data_download_web_service.py`

**当前状态：** download_initial_data() 不接收task_id参数

**需要修改：**

```python
def download_initial_data(
    self,
    years: float = 3.0,
    data_types: list[DataType] | None = None,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    task_id: str | None = None,  # ✅ 新增参数
) -> dict[str, Any]:
    """下载初始数据"""
    ...
    for i, date in enumerate(trading_days):
        result = self.download_single_day(
            date,
            daily_types,
            overwrite=True,
            task_id=task_id  # ✅ 传递task_id
        )

        # ✅ 更新进度到TaskQueueManager
        if task_id:
            try:
                task_manager = get_task_queue_manager()
                progress = int((i + 1) / total_days * 100)
                task_manager.update_task_status(
                    task_id=task_id,
                    status="running",
                    progress=progress,
                    current_step=f"正在下载第 {i+1}/{total_days} 天"
                )
            except Exception as e:
                logger.warning(f"更新任务进度失败: {e}")
```

**改动量：** 约30行

---

### 改动5: 调度器执行任务时传递task_id（20行）

**文件：** `zservices/jobs/data_update_scheduler.py`

**修改_execute_data_update_task()：**

```python
def _execute_data_update_task(self, task: DataUpdateTask, mongodb_task_id: str) -> bool:
    """执行数据更新任务"""
    try:
        # ... 原有逻辑 ...

        if task.task_type == DataUpdateTaskType.STOCK_PRICE:
            # 调用统一下载任务
            from zservices.jobs.unified_data_download_job import execute_daily_data_update
            result = execute_daily_data_update(
                data_types=task.metadata.get("data_types"),
                mongodb_task_id=mongodb_task_id,  # ✅ 传递task_id
                trace_id=trace_id
            )
```

---

## 📅 实施步骤（3-5天）

### Day 1: 增强TaskQueueManager

**任务：**
- [ ] 添加 is_downloading() 方法
- [ ] 添加 cancel_task() 方法
- [ ] 编写单元测试
- [ ] 测试通过

**验收：**
```python
from zservices.jobs.task_queue_manager import get_task_queue_manager
tm = get_task_queue_manager()
assert hasattr(tm, 'is_downloading')
assert hasattr(tm, 'cancel_task')
```

**预计时间：** 0.5-1天

---

### Day 2-3: UI集成TaskQueueManager

**Day 2任务：**
- [ ] 删除Session State函数（7个函数，400行）
- [ ] 删除所有Session State变量引用
- [ ] 添加TaskQueueManager导入
- [ ] 添加get_task_manager()辅助函数

**Day 3任务：**
- [ ] 重写下载按钮逻辑（3个按钮）
- [ ] 重写进度显示逻辑
- [ ] 功能测试
- [ ] 修复bug

**验收：**
- [ ] 点击按钮任务提交到MongoDB
- [ ] MongoDB中可以查询到任务
- [ ] UI可以显示进度
- [ ] 停止按钮可用

**预计时间：** 1.5-2天

---

### Day 4: 调度器统一到MongoDB

**任务：**
- [ ] 删除内存队列初始化
- [ ] 修改add_data_update_task()
- [ ] 简化_process_queues()
- [ ] 测试定时任务

**验收：**
- [ ] 调度器代码中无deque引用
- [ ] 定时任务提交到MongoDB
- [ ] 定时任务正常执行

**预计时间：** 0.5-1天

---

### Day 5: 清理和验收

**任务：**
- [ ] 删除废弃测试文件（2个）
- [ ] 删除废弃文档（3个）
- [ ] 更新README
- [ ] 所有测试通过
- [ ] 代码质量检查

**验收：**
- [ ] 无Session State引用
- [ ] 无内存队列引用
- [ ] 测试覆盖率>80%
- [ ] Ruff检查通过

**预计时间：** 0.5-1天

---

## ✅ 验收标准

### 功能验收

#### 场景1: UI触发下载

**步骤：**
1. 打开数据管理页面
2. 选择"stock_fundamental"
3. 选择"近3年"
4. 点击"初始化数据"

**预期：**
- [ ] ✅ 任务提交成功提示
- [ ] ✅ MongoDB中可查询到任务
- [ ] ✅ 进度条出现并更新
- [ ] ✅ 切换页面后回来，进度仍显示
- [ ] ✅ 停止按钮可用，点击后任务取消

#### 场景2: 后台任务可见

**步骤：**
1. 等待定时任务触发（或手动触发）
2. 打开UI

**预期：**
- [ ] ✅ UI可以看到后台任务
- [ ] ✅ 进度正常显示
- [ ] ✅ 可以取消后台任务

#### 场景3: 任务持久化

**步骤：**
1. 提交任务
2. 重启容器
3. 打开UI

**预期：**
- [ ] ✅ 任务仍在MongoDB中
- [ ] ✅ 状态保持（pending/running）
- [ ] ✅ 可以继续执行或查询

---

### 代码质量验收

```bash
# 语法检查
docker compose exec app sh -lc "python -m compileall ."

# Ruff检查
docker compose exec app sh -lc "ruff check --select E,F,B,I,UP"

# 测试
docker compose exec app sh -lc "pytest tests/unit/test_task_queue_manager_enhancements.py -v"
docker compose exec app sh -lc "pytest tests/integration/ -k task -v"

# 覆盖率
docker compose exec app sh -lc "pytest --cov=zservices/jobs/task_queue_manager --cov-report=term"
```

**标准：**
- [ ] 语法检查：0 error
- [ ] Ruff检查：0 error
- [ ] 测试通过率：100%
- [ ] 覆盖率：>80%

---

### 清理验收

```bash
# 检查Session State清理
grep -r "session_state\[\"download_" zui/
# 预期：无输出

# 检查内存队列清理
grep -r "task_queues = {" zservices/jobs/
grep -r "= deque()" zservices/jobs/
# 预期：无输出（或只在其他模块）

# 检查废弃函数
grep -r "process_pending_tasks\|check_download_completion\|init_download_state" zui/
# 预期：无输出
```

**标准：**
- [ ] 无Session State引用
- [ ] 无内存队列引用
- [ ] 无废弃函数引用

---

## ⚠️ 风险控制

### 风险矩阵

| 风险 | 概率 | 影响 | 缓解措施 | 应急方案 |
|------|------|------|---------|---------|
| MongoDB性能不足 | 🟢 5% | 🟢 低 | 任务量<10/天 | 增加索引 |
| 集成bug | 🟡 20% | 🟡 中 | 充分测试 | 快速修复 |
| 调度器逻辑错误 | 🟢 10% | 🟡 中 | 保留旧代码备份 | 回滚 |
| UI显示异常 | 🟡 15% | 🟢 低 | 分步测试 | 修复显示逻辑 |

**总体风险：** 🟢 低

---

### 回滚方案

如果实施失败，可以快速回滚：

**Step 1: 恢复代码**
```bash
git checkout -- zui/pages/data_management_page_modules/simplified_download_tab.py
git checkout -- zservices/jobs/data_update_scheduler.py
```

**Step 2: 清理MongoDB**
```bash
docker compose exec mongo mongosh trading_system --eval "db.download_tasks.drop()"
```

**Step 3: 重启服务**
```bash
docker compose restart app
```

**回滚时间：** <5分钟

---

## 📊 方案优势总结

### vs 保持现状

| 指标 | 现状 | 激活方案 | 改善 |
|------|------|---------|------|
| UI看到进度 | ❌ | ✅ | +100% |
| 任务持久化 | ❌ | ✅ | +100% |
| 多用户共享 | ❌ | ✅ | +100% |
| 代码简洁性 | 6/10 | 9/10 | +50% |

### vs Redis新建方案

| 指标 | Redis | MongoDB激活 | 优势 |
|------|-------|------------|------|
| 开发时间 | 6-8天 | 3-5天 | **-45%** |
| 新增代码 | 1750行 | 170行 | **-90%** |
| 净代码变化 | +850行 | -330行 | **净删除** |
| 重复开发 | 85% | 0% | **零重复** |
| 复用率 | 0% | 95% | **最大复用** |
| 脚本兼容 | ❌ | ✅ | **100%兼容** |
| 风险 | 中 | 低 | **-40%** |

---

## 🎯 不影响现有功能的保证

### 检查清单

- [ ] ✅ DownloadStatusManager保持独立（职责：历史记录）
- [ ] ✅ 缓存系统不受影响（Redis职责分离）
- [ ] ✅ 模型持久化不受影响（不同collection）
- [ ] ✅ 监控脚本继续工作（使用TaskQueueManager）
- [ ] ✅ 定时任务继续工作（统一到TaskQueueManager）
- [ ] ✅ 下载核心逻辑不变（download_single_day等）

### 改动范围明确

**仅改动：**
1. TaskQueueManager（+2个方法）
2. simplified_download_tab.py（重构状态管理）
3. data_update_scheduler.py（删除内存队列）

**不改动：**
1. ❌ 下载核心逻辑（download_coordinator, generic_tushare_adapter等）
2. ❌ 数据存储逻辑（storage_paths_provider等）
3. ❌ DownloadStatusManager
4. ❌ 缓存系统
5. ❌ 所有监控脚本

---

## 📝 实施前检查清单

在开始实施前，确认：

- [ ] ✅ 调研报告已审阅
- [ ] ✅ 方案设计已确认
- [ ] ✅ TaskQueueManager代码已理解
- [ ] ✅ 改动范围已明确
- [ ] ✅ 测试策略已制定
- [ ] ✅ 回滚方案已准备
- [ ] ✅ 当前下载任务已完成（或已确认可以中断）

---

## 🎊 方案总结

**方案名称：** TaskQueueManager激活方案

**核心特点：**
- ✅ **零重复开发** - 复用95%现有代码
- ✅ **净删除代码** - 删除500行，新增170行
- ✅ **完美融合** - 基于现有架构增强
- ✅ **技术统一** - MongoDB（不引入Redis）
- ✅ **向后兼容** - 脚本无需修改
- ✅ **风险最低** - 激活已知代码
- ✅ **时间最短** - 3-5天完成

**实施效果预期：**
1. UI可以看到所有任务（包括后台任务）
2. 切换页面状态保持
3. 多用户可以共享任务状态
4. 任务持久化，重启不丢失
5. 代码更简洁（净删除330行）

---

**文档版本：** v1.0-Final
**创建日期：** 2025-11-06
**基于：** 完整调研报告
**状态：** ✅ 可以实施
