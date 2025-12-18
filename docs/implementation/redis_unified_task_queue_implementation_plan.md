# ⚠️ 【已废弃】Redis统一任务队列实施计划

**文档状态：** ❌ **已废弃** - 存在重复开发问题
**废弃日期：** 2025-11-06
**废弃原因：**
1. 调研发现系统已有TaskQueueManager（MongoDB），功能完整度90%
2. 方案存在85%的重复开发
3. 未充分考虑现有实现
4. 技术选型缺乏充分论证

**替代方案：**
- ✅ 方案C：激活TaskQueueManager（MongoDB）
- 📄 实施文档：`FINAL_TASKQUEUE_ACTIVATION_PLAN.md`
- 📄 调研报告：`COMPLETE_RESEARCH_AND_FINAL_RECOMMENDATION.md`

**请勿使用本文档实施！**

---

# 原文档内容（仅供参考）

---

## 原计划：Redis统一任务队列实施计划（开发阶段）

**项目名称：** 方案B - Redis统一任务队列
**实施周期：** 6-8天
**系统状态：** 开发阶段，未上线
**实施策略：** 直接替换（无需零停机）
**创建日期：** 2025-11-06

---

## 📋 目录

1. [实施目标](#实施目标)
2. [架构设计](#架构设计)
3. [详细任务清单](#详细任务清单)
4. [代码改动范围](#代码改动范围)
5. [测试文件清理/修订计划](#测试文件清理修订计划)
6. [无用代码清理清单](#无用代码清理清单)
7. [实施检查点](#实施检查点)
8. [验收标准](#验收标准)
9. [风险控制](#风险控制)

---

## 🎯 实施目标

### 核心目标

1. **统一任务管理** - UI和后台调度器使用同一任务队列
2. **状态持久化** - 使用Redis替代Session State
3. **跨会话可见** - 所有用户/页面共享任务状态
4. **简化架构** - 单一真相源（Single Source of Truth）

### 非目标（明确排除）

- ❌ 零停机迁移（开发阶段无需考虑）
- ❌ 向后兼容（可以直接替换）
- ❌ 渐进式部署（一次性替换即可）

---

## 🏗️ 架构设计

### 当前架构（待替换）

```
┌─────────────┐
│ UI层        │
│ Session     │ ← 状态存储在内存中（会话级）
│ State       │
└─────────────┘

┌─────────────┐
│ 后台调度器  │
│ 内存队列    │ ← 状态存储在内存中（进程级）
│ _task_queue │
└─────────────┘

问题：两个系统完全隔离，互不通信
```

### 目标架构（方案B）

```
┌─────────────┐          读写         ┌─────────────┐
│ UI层        │ ──────────────────→  │   Redis     │
│             │                       │ 任务队列     │
└─────────────┘                       │ task:*      │
                                      │ status:*    │
                                      └─────────────┘
                                            ↑
                                            │ 读写
                                      ┌─────────────┐
                                      │ 后台调度器  │
                                      │             │
                                      └─────────────┘

优势：单一真相源，所有组件共享状态
```

### Redis数据结构设计

#### 1. 任务队列（List）

```python
# 待执行任务队列（FIFO）
Key: "task:queue:pending"
Type: List
Value: [task_id_1, task_id_2, ...]

# 运行中任务集合
Key: "task:queue:running"
Type: Set
Value: {task_id_1, task_id_2, ...}

# 已完成任务集合（保留24小时）
Key: "task:queue:completed"
Type: Sorted Set (按完成时间排序)
Value: {task_id: timestamp, ...}
```

#### 2. 任务详情（Hash）

```python
# 任务详细信息
Key: "task:detail:{task_id}"
Type: Hash
Fields:
  - task_type: "初始数据下载"
  - data_types: ["stock", "stock_fundamental"]
  - status: "running" | "completed" | "failed" | "cancelled"
  - created_at: timestamp
  - started_at: timestamp
  - completed_at: timestamp
  - progress: 0-100
  - current_step: "正在下载 stock_fundamental (64%)"
  - result: JSON encoded result
  - error: error message if failed
  - created_by: "ui" | "scheduler"
TTL: 24小时（完成后）
```

#### 3. 全局状态（String）

```python
# 是否有任务在运行（快速检查）
Key: "task:global:is_downloading"
Type: String
Value: "true" | "false"
TTL: 无
```

---

## ✅ 详细任务清单

### Phase 1: 基础设施准备（Day 1）

#### 1.1 Redis客户端封装

- [ ] 创建 `zinfra/redis/redis_client.py`
  - [ ] Redis连接管理（连接池）
  - [ ] 健康检查
  - [ ] 重连机制
  - [ ] 配置管理

- [ ] 创建 `zinfra/redis/redis_config.py`
  - [ ] Redis配置类
  - [ ] 从环境变量读取配置
  - [ ] 默认配置

**产出：**
- ✅ `zinfra/redis/redis_client.py`
- ✅ `zinfra/redis/redis_config.py`
- ✅ `zinfra/redis/__init__.py`

#### 1.2 任务数据模型

- [ ] 创建 `share/types/task_queue_types.py`
  - [ ] `TaskQueueItem` dataclass
  - [ ] `TaskStatus` enum
  - [ ] `TaskPriority` enum
  - [ ] 序列化/反序列化方法

**产出：**
- ✅ `share/types/task_queue_types.py`
- ✅ 完整的类型定义和文档

#### 1.3 配置更新

- [ ] 更新 `config/config.json`
  - [ ] 添加 Redis 配置段
  - [ ] 任务队列配置

- [ ] 更新 `.env.example`
  - [ ] 添加 REDIS_HOST, REDIS_PORT 等

**产出：**
- ✅ 配置文件更新完成

---

### Phase 2: 统一任务队列服务（Day 2-3）

#### 2.1 核心任务队列服务

- [ ] 创建 `zservices/queue/unified_task_queue.py`
  - [ ] `UnifiedTaskQueue` 类
  - [ ] 任务提交（`submit_task`）
  - [ ] 任务获取（`get_next_task`）
  - [ ] 状态更新（`update_task_status`）
  - [ ] 进度更新（`update_task_progress`）
  - [ ] 任务取消（`cancel_task`）
  - [ ] 查询方法（`get_task`, `get_running_tasks`）

**关键方法设计：**

```python
class UnifiedTaskQueue:
    def submit_task(
        self,
        task_type: str,
        data_types: list[str],
        params: dict,
        created_by: str = "ui"
    ) -> str:
        """提交任务到队列，返回task_id"""

    def get_next_task(self) -> TaskQueueItem | None:
        """获取下一个待执行任务（FIFO）"""

    def update_task_status(
        self,
        task_id: str,
        status: TaskStatus,
        result: dict | None = None,
        error: str | None = None
    ):
        """更新任务状态"""

    def update_task_progress(
        self,
        task_id: str,
        progress: int,
        current_step: str
    ):
        """更新任务进度"""

    def get_task(self, task_id: str) -> TaskQueueItem | None:
        """获取任务详情"""

    def get_running_tasks(self) -> list[TaskQueueItem]:
        """获取所有运行中的任务"""

    def is_downloading(self) -> bool:
        """检查是否有任务在执行"""

    def cancel_task(self, task_id: str) -> bool:
        """取消任务"""
```

**产出：**
- ✅ `zservices/queue/unified_task_queue.py` (约500行)
- ✅ `zservices/queue/__init__.py`
- ✅ 单元测试 `tests/unit/test_unified_task_queue.py`

#### 2.2 任务执行器

- [ ] 创建 `zservices/queue/task_executor.py`
  - [ ] `TaskExecutor` 类
  - [ ] 执行任务的统一接口
  - [ ] 与下载服务的集成
  - [ ] 进度回调机制

**产出：**
- ✅ `zservices/queue/task_executor.py` (约300行)

---

### Phase 3: 后台调度器改造（Day 4）

#### 3.1 修改调度器集成Redis

- [ ] 修改 `zservices/jobs/data_update_scheduler.py`
  - [ ] 删除内存队列（`_task_queue`, `_running_tasks`）
  - [ ] 集成 `UnifiedTaskQueue`
  - [ ] 修改 `_process_queues` 从Redis读取任务
  - [ ] 修改任务提交逻辑
  - [ ] 修改状态更新逻辑

**核心改动：**

```python
# 删除
class DataUpdateScheduler:
    def __init__(self, config):
        self._task_queue = deque()  # ❌ 删除
        self._running_tasks = {}     # ❌ 删除

# 新增
class DataUpdateScheduler:
    def __init__(self, config):
        self._task_queue_service = UnifiedTaskQueue()  # ✅ 新增
```

**产出：**
- ✅ 调度器代码改造完成
- ✅ 向后兼容的API保持不变

---

### Phase 4: UI层改造（Day 5-6）

#### 4.1 删除Session State状态管理

- [ ] 修改 `zui/pages/data_management_page_modules/simplified_download_tab.py`
  - [ ] 删除 `init_download_state()`
  - [ ] 删除 `start_download()`
  - [ ] 删除 `stop_download()`
  - [ ] 删除 `is_downloading()`
  - [ ] 删除所有 `st.session_state["download_*"]` 引用

**删除的函数：**
- ❌ `init_download_state()` (45-60行)
- ❌ `start_download()` (62-68行)
- ❌ `stop_download()` (71-77行)
- ❌ `request_stop_download()` (80-82行)
- ❌ `is_downloading()` (85-87行)

#### 4.2 集成UnifiedTaskQueue

- [ ] 新增状态查询方法
```python
def get_task_queue() -> UnifiedTaskQueue:
    """获取任务队列服务实例（单例）"""
    if "task_queue" not in st.session_state:
        st.session_state["task_queue"] = UnifiedTaskQueue()
    return st.session_state["task_queue"]
```

- [ ] 修改下载触发逻辑
```python
# 旧代码（删除）
st.session_state["pending_download_task"] = {...}
st.rerun()

# 新代码
task_queue = get_task_queue()
task_id = task_queue.submit_task(
    task_type="初始数据下载",
    data_types=selected_data_types,
    params={"years": years}
)
st.success(f"任务已提交：{task_id[:8]}...")
st.rerun()
```

- [ ] 修改进度显示逻辑
```python
# 旧代码（删除）
if not is_downloading():
    return

# 新代码
task_queue = get_task_queue()
running_tasks = task_queue.get_running_tasks()
if not running_tasks:
    return

for task in running_tasks:
    st.info(f"⏳ {task.task_type} 进行中...")
    st.progress(task.progress / 100.0)
    st.caption(task.current_step)
```

#### 4.3 删除异步任务处理代码

- [ ] 删除 `process_pending_tasks()` (93-153行)
- [ ] 删除 `check_download_completion()` (156-325行)

**理由：** 任务执行由后台调度器统一负责，UI只负责提交和查询

**产出：**
- ✅ UI层代码改造完成
- ✅ 净删除约400行代码
- ✅ 新增约150行集成代码

---

### Phase 5: 集成测试（Day 7）

#### 5.1 单元测试

- [ ] Redis客户端测试
  - [ ] `tests/unit/test_redis_client.py`
  - [ ] 连接管理
  - [ ] 错误处理

- [ ] 任务队列测试
  - [ ] `tests/unit/test_unified_task_queue.py`
  - [ ] 任务提交
  - [ ] 状态更新
  - [ ] 并发安全性

- [ ] 任务执行器测试
  - [ ] `tests/unit/test_task_executor.py`
  - [ ] 任务执行流程
  - [ ] 进度回调

#### 5.2 集成测试

- [ ] 端到端测试
  - [ ] `tests/integration/test_redis_task_queue_integration.py`
  - [ ] UI提交 → Redis → 调度器执行
  - [ ] 进度更新 → UI显示
  - [ ] 任务取消

#### 5.3 功能验证

**测试场景：**

1. **UI触发下载**
   - [ ] 点击"初始数据下载"
   - [ ] 任务提交到Redis
   - [ ] UI显示进度
   - [ ] 后台调度器执行
   - [ ] 完成后UI更新

2. **后台调度器触发**
   - [ ] 定时任务触发
   - [ ] 任务提交到Redis
   - [ ] UI可见任务状态
   - [ ] 执行完成

3. **任务取消**
   - [ ] 点击停止按钮
   - [ ] 任务状态更新为cancelled
   - [ ] 后台执行器检测并停止

4. **多用户场景**
   - [ ] 用户A提交任务
   - [ ] 用户B能看到任务状态
   - [ ] 切换页面后状态保持

**产出：**
- ✅ 所有测试通过
- ✅ 测试覆盖率 > 80%

---

### Phase 6: 清理和文档（Day 8）

#### 6.1 代码清理

**见下方"无用代码清理清单"章节**

#### 6.2 文档更新

- [ ] 更新 `README.md`
  - [ ] 架构说明
  - [ ] Redis依赖说明

- [ ] 创建 `docs/architecture/redis_task_queue_architecture.md`
  - [ ] 架构图
  - [ ] 数据流图
  - [ ] API文档

- [ ] 更新 `docs/deployment/deployment_guide.md`
  - [ ] Redis配置说明
  - [ ] 环境变量配置

**产出：**
- ✅ 完整的架构文档
- ✅ API参考文档
- ✅ 部署指南更新

---

## 📂 代码改动范围

### 新增文件（约1500行）

| 文件路径 | 功能 | 预估行数 |
|---------|------|----------|
| `zinfra/redis/redis_client.py` | Redis客户端封装 | 200 |
| `zinfra/redis/redis_config.py` | Redis配置 | 50 |
| `share/types/task_queue_types.py` | 任务队列类型定义 | 150 |
| `zservices/queue/unified_task_queue.py` | 统一任务队列服务 | 500 |
| `zservices/queue/task_executor.py` | 任务执行器 | 300 |
| `tests/unit/test_redis_client.py` | Redis客户端测试 | 100 |
| `tests/unit/test_unified_task_queue.py` | 任务队列测试 | 150 |
| `tests/integration/test_redis_task_queue_integration.py` | 集成测试 | 200 |

### 修改文件（约800行改动）

| 文件路径 | 改动类型 | 预估改动 |
|---------|---------|----------|
| `zservices/jobs/data_update_scheduler.py` | 重构 | 300行改动 |
| `zui/pages/data_management_page_modules/simplified_download_tab.py` | 重构 | 400行改动 |
| `config/config.json` | 新增配置 | 20行 |
| `.env.example` | 新增配置 | 10行 |
| `requirements.txt` | 依赖更新 | 2行 |

### 删除文件（约500行）

**见下方"无用代码清理清单"章节**

---

## 🧪 测试文件清理/修订计划

### 需要删除的测试文件

| 文件路径 | 删除理由 | 确认状态 |
|---------|---------|----------|
| `tests/unit/test_download_mixin.py` | Session State相关，已废弃 | ⏳ 待确认 |
| `tests/integration/test_async_download_handlers.py` | 异步下载机制已替换 | ⏳ 待确认 |

### 需要修订的测试文件

| 文件路径 | 修订内容 | 预估工作量 |
|---------|---------|-----------|
| `tests/integration/test_data_download_web_service_integration.py` | 移除Session State断言，增加Redis任务队列断言 | 2小时 |
| `tests/contracts/test_download_entry_contract.py` | 更新下载入口契约测试 | 1小时 |
| `tests/contracts/test_data_download_facade_contract.py` | 更新下载器契约测试（Facade 入口） | 1小时 |

### 新增测试文件

| 文件路径 | 测试内容 | 预估工作量 |
|---------|---------|-----------|
| `tests/unit/test_redis_client.py` | Redis客户端单元测试 | 3小时 |
| `tests/unit/test_unified_task_queue.py` | 任务队列单元测试 | 4小时 |
| `tests/unit/test_task_executor.py` | 任务执行器单元测试 | 3小时 |
| `tests/integration/test_redis_task_queue_integration.py` | 端到端集成测试 | 5小时 |
| `tests/contracts/test_task_queue_contract.py` | 任务队列契约测试 | 2小时 |

### 测试策略

1. **优先级1：核心功能测试**
   - 任务提交和执行
   - 状态更新和查询
   - 并发安全性

2. **优先级2：集成测试**
   - UI → Redis → 调度器 完整流程
   - 错误处理和恢复

3. **优先级3：边缘情况**
   - Redis连接失败
   - 任务执行超时
   - 并发冲突

---

## 🗑️ 无用代码清理清单

### A. Session State相关代码（删除）

#### A.1 UI层状态管理

**文件：** `zui/pages/data_management_page_modules/simplified_download_tab.py`

删除的函数和变量：
```python
# Line 46-60: init_download_state()
def init_download_state():
    """初始化下载状态"""
    if "download_in_progress" not in st.session_state:
        st.session_state["download_in_progress"] = False
    # ... ❌ 删除整个函数

# Line 62-77: start_download(), stop_download()
def start_download(...): ...  # ❌ 删除
def stop_download(): ...       # ❌ 删除
def request_stop_download(): ...  # ❌ 删除
def is_downloading(): ...      # ❌ 删除

# Line 93-153: process_pending_tasks()
def process_pending_tasks(): ...  # ❌ 删除整个函数

# Line 156-325: check_download_completion()
def check_download_completion(): ...  # ❌ 删除整个函数
```

**预计删除：** 约400行

#### A.2 Session State引用

**文件：** `zui/pages/data_management_page_modules/simplified_download_tab.py`

全局搜索并删除：
```python
st.session_state["download_in_progress"]  # ❌ 删除所有引用
st.session_state["download_start_time"]   # ❌ 删除所有引用
st.session_state["download_type"]         # ❌ 删除所有引用
st.session_state["download_data_types"]   # ❌ 删除所有引用
st.session_state["stop_download_requested"]  # ❌ 删除所有引用
st.session_state["pending_download_task"]    # ❌ 删除所有引用
st.session_state["download_completed"]       # ❌ 删除所有引用
st.session_state["download_result"]          # ❌ 删除所有引用
st.session_state["download_error"]           # ❌ 删除所有引用
```

**预计删除：** 约50处引用

---

### B. 内存队列相关代码（删除）

#### B.1 调度器内存队列

**文件：** `zservices/jobs/data_update_scheduler.py`

删除的属性和方法：
```python
class DataUpdateScheduler:
    def __init__(self, config):
        self._task_queue = deque()  # ❌ 删除
        self._running_tasks = {}     # ❌ 删除
        self._completed_tasks = deque(maxlen=100)  # ❌ 删除

    def add_task(self, task): ...  # ❌ 删除或重构为调用Redis
    def _get_next_task(self): ...  # ❌ 删除或重构为调用Redis
    def _update_task_status(self, task_id, status): ...  # ❌ 删除或重构
```

**预计删除/重构：** 约300行

---

### C. 过时的工具脚本（删除）

#### C.1 下载状态监控脚本

| 文件路径 | 删除理由 | 替代方案 |
|---------|---------|---------|
| `tools/dev/monitor_download_status.py` | Session State监控，已废弃 | Redis CLI查询 |
| `tools/analysis/snapshot_download_status.py` | 基于内存状态，已废弃 | Redis状态快照 |
| `scripts/ops/query_download_progress.py` | 查询内存队列，已废弃 | 新的Redis查询脚本 |

**预计删除：** 3个文件，约400行

#### C.2 创建新的Redis工具脚本

**新增：** `scripts/ops/redis_task_queue_monitor.py`
```python
"""Redis任务队列监控脚本

功能：
- 查看当前任务队列状态
- 监控运行中的任务
- 查看历史任务
"""
```

**预计新增：** 约200行

---

### D. 过时的文档（删除/更新）

#### D.1 删除的文档

| 文件路径 | 删除理由 |
|---------|---------|
| `docs/summary/async_download_implementation_summary.md` | Session State异步方案文档 |
| `docs/implementation/async_download_complete_20251104.md` | 旧异步方案实施文档 |
| `docs/analysis/download_implementation_analysis_20251104.md` | 基于Session State的分析 |

**预计删除：** 3个文档

#### D.2 更新的文档

| 文件路径 | 更新内容 |
|---------|---------|
| `README.md` | 更新架构说明，增加Redis依赖说明 |
| `docs/architecture/DOWNLOADER_REFACTORING_PLAN.md` | 标记为已完成，增加方案B链接 |

---

### E. 混淆风险代码（重命名/注释）

#### E.1 遗留命名

**文件：** `zservices/data/data_download_web_service.py`

如果有类似这样的方法：
```python
def get_download_status(self):
    """获取下载状态（旧方法，基于内存）"""
    # ⚠️ 标记为废弃
    # 改为调用 UnifiedTaskQueue
```

添加废弃警告：
```python
@deprecated("请使用 UnifiedTaskQueue.get_running_tasks()")
def get_download_status(self):
    ...
```

或直接删除并更新所有调用点。

---

### F. 配置清理

#### F.1 删除无用配置

**文件：** `config/config.json`

检查并删除：
```json
{
  "download": {
    "session_state_timeout": 3600,  // ❌ 删除（不再使用Session State）
    "max_concurrent_ui_tasks": 1    // ❌ 删除（由Redis统一管理）
  }
}
```

#### F.2 新增Redis配置

```json
{
  "redis": {
    "host": "redis",
    "port": 6379,
    "db": 0,
    "password": null,
    "task_queue": {
      "max_concurrent_tasks": 3,
      "task_ttl_hours": 24,
      "queue_prefix": "task:"
    }
  }
}
```

---

## 📋 清理检查清单

使用此清单确保没有遗漏：

### 代码清理

- [ ] 删除 `simplified_download_tab.py` 中的 Session State 函数
- [ ] 删除 `data_update_scheduler.py` 中的内存队列
- [ ] 删除所有 `st.session_state["download_*"]` 引用
- [ ] 删除 `process_pending_tasks()` 函数
- [ ] 删除 `check_download_completion()` 函数
- [ ] 搜索项目中所有 `session_state.*download` 引用并清理

### 测试清理

- [ ] 删除 `test_download_mixin.py`
- [ ] 删除 `test_async_download_handlers.py`
- [ ] 更新所有集成测试中的Session State断言
- [ ] 新增Redis任务队列测试

### 脚本清理

- [ ] 删除 `monitor_download_status.py`
- [ ] 删除 `snapshot_download_status.py`
- [ ] 删除 `query_download_progress.py`
- [ ] 创建新的Redis监控脚本

### 文档清理

- [ ] 删除 `async_download_implementation_summary.md`
- [ ] 删除 `async_download_complete_20251104.md`
- [ ] 删除 `download_implementation_analysis_20251104.md`
- [ ] 更新 `README.md`
- [ ] 创建新的Redis架构文档

### 配置清理

- [ ] 删除无用的下载配置项
- [ ] 添加Redis配置
- [ ] 更新 `.env.example`

---

## 🔍 实施检查点

### Checkpoint 1: 基础设施就绪（Day 1结束）

**验收标准：**
- [ ] Redis客户端可以连接并执行基本操作
- [ ] 任务数据模型定义完整
- [ ] 配置文件更新完成

**验收方法：**
```python
# 测试Redis连接
from zinfra.redis import get_redis_client
client = get_redis_client()
client.ping()  # 应返回True
```

---

### Checkpoint 2: 任务队列服务可用（Day 3结束）

**验收标准：**
- [ ] UnifiedTaskQueue 所有方法实现完成
- [ ] 单元测试覆盖率 > 80%
- [ ] 可以提交和查询任务

**验收方法：**
```python
# 测试任务提交和查询
from zservices.queue import UnifiedTaskQueue
queue = UnifiedTaskQueue()
task_id = queue.submit_task("测试任务", ["stock"], {})
task = queue.get_task(task_id)
assert task is not None
assert task.task_type == "测试任务"
```

---

### Checkpoint 3: 后台调度器集成完成（Day 4结束）

**验收标准：**
- [ ] 调度器不再使用内存队列
- [ ] 定时任务可以提交到Redis
- [ ] 调度器可以从Redis获取任务执行

**验收方法：**
```python
# 检查调度器状态
from zservices.jobs import get_scheduler
scheduler = get_scheduler()
# 应该没有 _task_queue 属性
assert not hasattr(scheduler, '_task_queue')
# 应该有 _task_queue_service 属性
assert hasattr(scheduler, '_task_queue_service')
```

---

### Checkpoint 4: UI集成完成（Day 6结束）

**验收标准：**
- [ ] UI不再使用Session State存储下载状态
- [ ] 点击下载按钮任务提交到Redis
- [ ] 进度显示从Redis读取

**验收方法：**
- 打开UI，点击"初始数据下载"
- 检查Redis中是否有任务：`redis-cli LLEN task:queue:pending`
- UI应显示任务进度

---

### Checkpoint 5: 集成测试通过（Day 7结束）

**验收标准：**
- [ ] 所有单元测试通过
- [ ] 所有集成测试通过
- [ ] 端到端测试场景全部验证

**验收方法：**
```bash
# 运行所有测试
pytest tests/unit/test_unified_task_queue.py -v
pytest tests/integration/test_redis_task_queue_integration.py -v

# 测试覆盖率
pytest --cov=zservices/queue --cov-report=html
# 覆盖率应 > 80%
```

---

### Checkpoint 6: 清理完成（Day 8结束）

**验收标准：**
- [ ] 所有无用代码已删除
- [ ] 所有无用测试已删除
- [ ] 所有无用脚本已删除
- [ ] 所有无用文档已删除/更新
- [ ] 新文档已创建

**验收方法：**
- 运行清理检查脚本：
```bash
# 检查是否还有Session State引用
grep -r "session_state\[\"download_" zui/
# 应该没有输出

# 检查是否还有内存队列引用
grep -r "_task_queue = deque" zservices/
# 应该没有输出
```

---

## ✅ 验收标准

### 功能性验收

#### 1. UI触发下载

**测试步骤：**
1. 访问数据管理页面
2. 选择"stock_fundamental"数据类型
3. 选择"近3年"
4. 点击"初始化数据"按钮

**预期结果：**
- ✅ 按钮立即变灰
- ✅ UI显示任务已提交提示
- ✅ 进度条出现并开始更新
- ✅ 可以看到当前步骤（如"正在下载 stock_fundamental (64%)"）
- ✅ 切换到其他页面再回来，进度仍然显示
- ✅ 停止按钮可用
- ✅ 点击停止后任务取消

#### 2. 后台调度器触发

**测试步骤：**
1. 等待定时任务触发（或手动触发）
2. 打开UI数据管理页面

**预期结果：**
- ✅ UI显示后台任务正在执行
- ✅ 可以看到任务详情
- ✅ 进度实时更新

#### 3. 多用户/多标签页

**测试步骤：**
1. 用户A打开页面并提交下载任务
2. 用户B打开另一个浏览器/标签页
3. 查看任务状态

**预期结果：**
- ✅ 用户B可以看到用户A提交的任务
- ✅ 两个用户看到的进度一致
- ✅ 用户B可以取消用户A的任务

#### 4. 任务持久化

**测试步骤：**
1. 提交一个下载任务
2. 重启应用容器
3. 再次打开UI

**预期结果：**
- ✅ 任务仍在运行中
- ✅ 进度保持
- ✅ 任务可以继续执行或被查询

---

### 性能验收

| 指标 | 目标值 | 验收方法 |
|------|--------|----------|
| 任务提交延迟 | < 100ms | 时间戳对比 |
| 状态查询延迟 | < 50ms | Redis查询耗时 |
| UI刷新延迟 | < 200ms | 浏览器性能工具 |
| Redis连接池 | 最大10个 | Redis INFO clients |

---

### 代码质量验收

| 指标 | 目标值 | 验收方法 |
|------|--------|----------|
| 测试覆盖率 | > 80% | pytest --cov |
| Linter检查 | 0 error | ruff check |
| 类型检查 | 0 error | mypy --strict |
| 文档完整性 | 所有公共API有文档 | 人工检查 |

---

### 清理验收

- [ ] ❌ 项目中不存在 `session_state["download_*"]` 引用
- [ ] ❌ 项目中不存在 `_task_queue = deque()` 引用
- [ ] ❌ 项目中不存在 `process_pending_tasks()` 函数
- [ ] ❌ 项目中不存在 `check_download_completion()` 函数
- [ ] ✅ 所有废弃的测试文件已删除
- [ ] ✅ 所有废弃的脚本已删除
- [ ] ✅ 所有废弃的文档已删除/更新

---

## ⚠️ 风险控制

### 风险1: Redis连接失败

**概率：** 中
**影响：** 高

**缓解措施：**
1. 实现健康检查和自动重连
2. 增加连接超时配置
3. 提供降级方案（日志记录，但不中断服务）

**应急方案：**
```python
# 如果Redis不可用，记录错误但不崩溃
try:
    task_queue.submit_task(...)
except RedisConnectionError:
    logger.error("Redis连接失败，任务未提交")
    st.error("系统暂时不可用，请稍后重试")
```

---

### 风险2: 数据序列化错误

**概率：** 中
**影响：** 中

**缓解措施：**
1. 使用标准的JSON序列化
2. 添加schema验证
3. 提供详细的错误日志

**应急方案：**
- 失败的任务记录到文件
- 提供手动恢复工具

---

### 风险3: 并发冲突

**概率：** 低
**影响：** 中

**缓解措施：**
1. 使用Redis的原子操作（LPUSH, RPOP等）
2. 使用分布式锁保护关键区域
3. 充分测试并发场景

---

### 风险4: 历史数据丢失

**概率：** 低
**影响：** 低（开发阶段可接受）

**缓解措施：**
1. 迁移前导出现有任务数据（如果有）
2. 保留Session State代码作为参考

**应急方案：**
- 开发阶段可以接受历史数据丢失
- 如需要，可以从日志恢复

---

## 📅 实施时间表

| 阶段 | 时间 | 里程碑 |
|------|------|--------|
| **Phase 1** | Day 1 | ✅ 基础设施就绪 |
| **Phase 2** | Day 2-3 | ✅ 任务队列服务可用 |
| **Phase 3** | Day 4 | ✅ 后台调度器集成完成 |
| **Phase 4** | Day 5-6 | ✅ UI集成完成 |
| **Phase 5** | Day 7 | ✅ 集成测试通过 |
| **Phase 6** | Day 8 | ✅ 清理和文档完成 |

---

## 📝 实施日志

### Day 1
- [ ] Redis客户端实现
- [ ] 数据模型定义
- [ ] 配置更新
- [ ] ✅ Checkpoint 1通过

### Day 2-3
- [ ] UnifiedTaskQueue实现
- [ ] TaskExecutor实现
- [ ] 单元测试
- [ ] ✅ Checkpoint 2通过

### Day 4
- [ ] 调度器改造
- [ ] 集成测试
- [ ] ✅ Checkpoint 3通过

### Day 5-6
- [ ] UI层改造
- [ ] Session State清理
- [ ] 功能测试
- [ ] ✅ Checkpoint 4通过

### Day 7
- [ ] 集成测试
- [ ] 性能测试
- [ ] ✅ Checkpoint 5通过

### Day 8
- [ ] 代码清理
- [ ] 测试清理
- [ ] 文档更新
- [ ] ✅ Checkpoint 6通过
- [ ] ✅ 项目完成

---

## 🎯 成功标准

项目被认为成功完成，当且仅当：

1. ✅ 所有功能性验收测试通过
2. ✅ 所有性能验收指标达标
3. ✅ 所有代码质量验收通过
4. ✅ 所有清理验收项完成
5. ✅ 所有检查点通过
6. ✅ 文档完整且准确

---

## 📞 支持和反馈

**实施过程中如遇问题：**
1. 查阅本文档的风险控制章节
2. 检查实施检查点是否都通过
3. 查看Redis日志：`docker compose logs redis`
4. 查看应用日志：`docker compose logs app`

**文档维护：**
- 本文档在实施过程中应持续更新
- 实际进度与计划有偏差时及时调整
- 记录所有重要决策和变更

---

**文档版本：** v1.0
**创建日期：** 2025-11-06
**最后更新：** 2025-11-06
**状态：** ⏳ 待实施
