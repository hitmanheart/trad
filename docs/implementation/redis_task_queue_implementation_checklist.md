# ⚠️ 【已废弃】Redis任务队列实施检查清单

**文档状态：** ❌ **已废弃**
**废弃日期：** 2025-11-06
**废弃原因：** 基于错误的技术选型和未充分调研的假设

**替代方案：**
- ✅ 方案C：激活TaskQueueManager（MongoDB）
- 📄 实施文档：`FINAL_TASKQUEUE_ACTIVATION_PLAN.md`

**请勿使用本检查清单！**

---

# 原检查清单内容（仅供参考）

---

## 原计划：Redis任务队列实施检查清单

**项目：** 方案B - Redis统一任务队列
**预计周期：** 6-8天
**实施日期：** _____________
**实施人员：** _____________

---

## 使用说明

- ✅ 已完成
- ⏳ 进行中
- ⏸️ 暂停
- ❌ 跳过
- 🔄 需要返工

---

## Phase 1: 基础设施准备（Day 1）

### 1.1 Redis客户端封装

- [ ] 创建 `zinfra/redis/` 目录
- [ ] 创建 `zinfra/redis/redis_client.py`
  - [ ] RedisClient 类定义
  - [ ] 连接池管理
  - [ ] 健康检查方法
  - [ ] 自动重连机制
  - [ ] 错误处理和日志
- [ ] 创建 `zinfra/redis/redis_config.py`
  - [ ] RedisConfig dataclass
  - [ ] 从环境变量读取配置
  - [ ] 默认配置值
- [ ] 创建 `zinfra/redis/__init__.py`
  - [ ] 导出 get_redis_client() 函数
  - [ ] 单例模式实现

**验收：**
- [ ] 可以成功连接Redis
- [ ] `get_redis_client().ping()` 返回 True
- [ ] 连接失败时有清晰的错误提示

---

### 1.2 任务数据模型

- [ ] 创建 `share/types/task_queue_types.py`
  - [ ] `TaskStatus` enum (pending/running/completed/failed/cancelled)
  - [ ] `TaskPriority` enum (high/normal/low)
  - [ ] `TaskQueueItem` dataclass
    - [ ] task_id: str
    - [ ] task_type: str
    - [ ] data_types: list[str]
    - [ ] params: dict
    - [ ] status: TaskStatus
    - [ ] priority: TaskPriority
    - [ ] created_at: datetime
    - [ ] started_at: datetime | None
    - [ ] completed_at: datetime | None
    - [ ] progress: int (0-100)
    - [ ] current_step: str
    - [ ] result: dict | None
    - [ ] error: str | None
    - [ ] created_by: str ("ui" | "scheduler")
  - [ ] `to_dict()` 方法（序列化）
  - [ ] `from_dict()` 方法（反序列化）

**验收：**
- [ ] 所有字段类型正确
- [ ] 序列化/反序列化测试通过
- [ ] 类型注解完整

---

### 1.3 配置更新

- [ ] 更新 `config/config.json`
  ```json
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
  ```
- [ ] 更新 `.env.example`
  ```
  REDIS_HOST=redis
  REDIS_PORT=6379
  REDIS_DB=0
  REDIS_PASSWORD=
  ```
- [ ] 验证 docker-compose.yml 中 redis 服务已配置

**验收：**
- [ ] 配置可以正确加载
- [ ] Redis容器可以正常启动

---

### ✅ Checkpoint 1: 基础设施就绪

- [ ] Redis客户端可以连接
- [ ] 任务数据模型定义完整
- [ ] 配置文件更新完成
- [ ] 运行测试：
  ```python
  from zinfra.redis import get_redis_client
  client = get_redis_client()
  assert client.ping()
  ```

---

## Phase 2: 统一任务队列服务（Day 2-3）

### 2.1 核心任务队列服务

- [ ] 创建 `zservices/queue/` 目录
- [ ] 创建 `zservices/queue/unified_task_queue.py`

**UnifiedTaskQueue 类方法：**

- [ ] `__init__(self, redis_client=None)`
  - [ ] Redis客户端初始化
  - [ ] 配置加载

- [ ] `submit_task(task_type, data_types, params, created_by="ui") -> str`
  - [ ] 生成唯一 task_id（UUID）
  - [ ] 创建 TaskQueueItem 对象
  - [ ] 序列化并存储到 Redis Hash
  - [ ] 添加到待执行队列（List）
  - [ ] 返回 task_id

- [ ] `get_next_task() -> TaskQueueItem | None`
  - [ ] 从队列右侧弹出任务（RPOP）
  - [ ] 反序列化任务详情
  - [ ] 标记为运行中（添加到 running set）
  - [ ] 返回任务对象

- [ ] `update_task_status(task_id, status, result=None, error=None)`
  - [ ] 更新任务状态
  - [ ] 记录完成时间（如果已完成）
  - [ ] 从运行集合移除（如果完成）
  - [ ] 添加到已完成集合（如果完成）

- [ ] `update_task_progress(task_id, progress, current_step)`
  - [ ] 更新进度字段
  - [ ] 更新当前步骤描述

- [ ] `get_task(task_id) -> TaskQueueItem | None`
  - [ ] 从Redis读取任务详情
  - [ ] 反序列化并返回

- [ ] `get_running_tasks() -> list[TaskQueueItem]`
  - [ ] 获取运行中任务集合
  - [ ] 批量读取任务详情
  - [ ] 返回任务列表

- [ ] `is_downloading() -> bool`
  - [ ] 检查运行中任务集合是否为空
  - [ ] 返回布尔值

- [ ] `cancel_task(task_id) -> bool`
  - [ ] 更新任务状态为 cancelled
  - [ ] 从运行集合移除
  - [ ] 返回是否成功

- [ ] `get_completed_tasks(limit=10) -> list[TaskQueueItem]`
  - [ ] 从已完成集合获取最近N个任务
  - [ ] 返回任务列表

- [ ] `cleanup_old_tasks(hours=24)`
  - [ ] 删除超过指定时间的已完成任务
  - [ ] 清理对应的详情Hash

**验收：**
- [ ] 所有方法实现完成
- [ ] 添加完整的类型注解
- [ ] 添加详细的文档字符串
- [ ] 错误处理完善

---

### 2.2 任务执行器

- [ ] 创建 `zservices/queue/task_executor.py`

**TaskExecutor 类方法：**

- [ ] `__init__(task_queue, web_service)`
  - [ ] 初始化任务队列引用
  - [ ] 初始化下载服务引用

- [ ] `execute_task(task: TaskQueueItem)`
  - [ ] 根据 task_type 路由到对应的执行方法
  - [ ] 更新任务状态为 running
  - [ ] 执行任务
  - [ ] 更新进度（通过回调）
  - [ ] 更新任务状态为 completed/failed
  - [ ] 错误处理和重试

- [ ] `_execute_daily_update(task)`
  - [ ] 调用 web_service.trigger_daily_update()
  - [ ] 进度回调

- [ ] `_execute_initial_download(task)`
  - [ ] 调用 web_service.download_initial_data()
  - [ ] 进度回调

- [ ] `_create_progress_callback(task_id) -> Callable`
  - [ ] 返回一个进度回调函数
  - [ ] 回调函数更新Redis中的任务进度

**验收：**
- [ ] 可以执行不同类型的任务
- [ ] 进度更新正常工作
- [ ] 错误处理完善

---

### 2.3 单元测试

- [ ] 创建 `tests/unit/test_unified_task_queue.py`
  - [ ] 测试任务提交
  - [ ] 测试任务获取
  - [ ] 测试状态更新
  - [ ] 测试进度更新
  - [ ] 测试任务查询
  - [ ] 测试任务取消
  - [ ] 测试并发安全性

- [ ] 创建 `tests/unit/test_task_executor.py`
  - [ ] 测试任务执行流程
  - [ ] 测试进度回调
  - [ ] 测试错误处理

**验收：**
- [ ] 所有测试通过
- [ ] 测试覆盖率 > 80%

---

### ✅ Checkpoint 2: 任务队列服务可用

- [ ] UnifiedTaskQueue 所有方法实现完成
- [ ] 单元测试通过
- [ ] 运行测试：
  ```python
  from zservices.queue import UnifiedTaskQueue
  queue = UnifiedTaskQueue()
  task_id = queue.submit_task("测试", ["stock"], {})
  task = queue.get_task(task_id)
  assert task is not None
  ```

---

## Phase 3: 后台调度器改造（Day 4）

### 3.1 修改调度器

- [ ] 打开 `zservices/jobs/data_update_scheduler.py`

**删除内存队列：**
- [ ] 删除 `self._task_queue = deque()`
- [ ] 删除 `self._running_tasks = {}`
- [ ] 删除 `self._completed_tasks = deque()`

**新增Redis集成：**
- [ ] 添加 `self._task_queue_service = UnifiedTaskQueue()`
- [ ] 添加 `self._task_executor = TaskExecutor(...)`

**修改方法：**
- [ ] 修改 `add_task()` - 调用 `task_queue_service.submit_task()`
- [ ] 修改 `_process_queues()` - 从Redis获取任务
- [ ] 修改 `_execute_task()` - 使用 TaskExecutor
- [ ] 修改 `get_task_status()` - 从Redis读取
- [ ] 删除或重构其他内存队列相关方法

**验收：**
- [ ] 调度器不再使用内存队列
- [ ] 所有任务通过Redis管理
- [ ] 向后兼容的API正常工作

---

### 3.2 集成测试

- [ ] 创建 `tests/integration/test_scheduler_redis_integration.py`
  - [ ] 测试调度器提交任务到Redis
  - [ ] 测试调度器从Redis获取任务
  - [ ] 测试任务执行流程
  - [ ] 测试状态更新

**验收：**
- [ ] 集成测试通过

---

### ✅ Checkpoint 3: 后台调度器集成完成

- [ ] 调度器不再有 `_task_queue` 属性
- [ ] 调度器有 `_task_queue_service` 属性
- [ ] 定时任务可以提交到Redis
- [ ] 运行测试：
  ```python
  from zservices.jobs import get_scheduler
  scheduler = get_scheduler()
  assert not hasattr(scheduler, '_task_queue')
  assert hasattr(scheduler, '_task_queue_service')
  ```

---

## Phase 4: UI层改造（Day 5-6）

### 4.1 删除Session State代码

- [ ] 打开 `zui/pages/data_management_page_modules/simplified_download_tab.py`

**删除的函数：**
- [ ] 删除 `init_download_state()` (Line 46-60)
- [ ] 删除 `start_download()` (Line 62-68)
- [ ] 删除 `stop_download()` (Line 71-77)
- [ ] 删除 `request_stop_download()` (Line 80-82)
- [ ] 删除 `is_downloading()` (Line 85-87)
- [ ] 删除 `process_pending_tasks()` (Line 93-153)
- [ ] 删除 `check_download_completion()` (Line 156-325)

**删除的Session State引用：**
- [ ] 搜索并删除所有 `st.session_state["download_in_progress"]`
- [ ] 搜索并删除所有 `st.session_state["download_start_time"]`
- [ ] 搜索并删除所有 `st.session_state["download_type"]`
- [ ] 搜索并删除所有 `st.session_state["download_data_types"]`
- [ ] 搜索并删除所有 `st.session_state["stop_download_requested"]`
- [ ] 搜索并删除所有 `st.session_state["pending_download_task"]`
- [ ] 搜索并删除所有 `st.session_state["download_completed"]`
- [ ] 搜索并删除所有 `st.session_state["download_result"]`
- [ ] 搜索并删除所有 `st.session_state["download_error"]`

**验收：**
- [ ] 全局搜索 `session_state["download_` 无结果
- [ ] 代码可以正常import（无语法错误）

---

### 4.2 集成UnifiedTaskQueue

**新增辅助函数：**
- [ ] 添加 `get_task_queue() -> UnifiedTaskQueue`
  ```python
  @st.cache_resource
  def get_task_queue() -> UnifiedTaskQueue:
      """获取任务队列服务实例（单例）"""
      return UnifiedTaskQueue()
  ```

**修改下载按钮（手动触发当日更新）：**
- [ ] 删除旧的 `pending_download_task` 逻辑
- [ ] 添加新的任务提交逻辑：
  ```python
  if st.button("手动触发当日更新", disabled=downloading):
      task_queue = get_task_queue()
      task_id = task_queue.submit_task(
          task_type="当日数据更新",
          data_types=all_data_types,
          params={},
          created_by="ui"
      )
      st.success(f"✅ 任务已提交：{task_id[:8]}...")
      st.rerun()
  ```

**修改下载按钮（初始数据下载）：**
- [ ] 删除旧的 `pending_download_task` 逻辑
- [ ] 添加新的任务提交逻辑（同上）

**修改进度显示：**
- [ ] 重写 `render_download_progress()`
  ```python
  def render_download_progress():
      task_queue = get_task_queue()
      running_tasks = task_queue.get_running_tasks()

      if not running_tasks:
          return

      for task in running_tasks:
          st.info(f"⏳ {task.task_type} 进行中...")
          st.progress(task.progress / 100.0)
          st.caption(task.current_step)

          # 停止按钮
          if st.button("🛑 停止下载", key=f"stop_{task.task_id}"):
              task_queue.cancel_task(task.task_id)
              st.rerun()
  ```

**修改按钮禁用逻辑：**
- [ ] 将 `downloading = is_downloading()` 改为：
  ```python
  task_queue = get_task_queue()
  downloading = task_queue.is_downloading()
  ```

**验收：**
- [ ] UI可以正常渲染
- [ ] 点击按钮任务提交到Redis
- [ ] 进度显示正常

---

### 4.3 删除导入

- [ ] 删除 `import threading`（如果不再使用）
- [ ] 检查其他无用导入

---

### ✅ Checkpoint 4: UI集成完成

- [ ] UI不再使用Session State
- [ ] 点击下载按钮任务提交到Redis
- [ ] 手动测试：
  - [ ] 打开UI
  - [ ] 点击"初始数据下载"
  - [ ] 检查Redis：`docker compose exec redis redis-cli LLEN task:queue:pending`
  - [ ] 应该返回 > 0

---

## Phase 5: 集成测试（Day 7）

### 5.1 单元测试（补充）

- [ ] `tests/unit/test_redis_client.py`
  - [ ] 连接管理测试
  - [ ] 健康检查测试
  - [ ] 错误处理测试

**验收：**
- [ ] 所有测试通过

---

### 5.2 集成测试

- [ ] `tests/integration/test_redis_task_queue_integration.py`
  - [ ] 端到端流程测试（UI → Redis → 调度器）
  - [ ] 进度更新测试
  - [ ] 任务取消测试
  - [ ] 并发场景测试

**验收：**
- [ ] 所有测试通过

---

### 5.3 功能验证

**场景1: UI触发下载**
- [ ] 打开数据管理页面
- [ ] 选择数据类型
- [ ] 点击"初始化数据"
- [ ] ✅ 任务提交成功提示
- [ ] ✅ 进度条出现
- [ ] ✅ 进度实时更新
- [ ] ✅ 停止按钮可用
- [ ] ✅ 切换页面后再回来，进度仍显示

**场景2: 后台调度器触发**
- [ ] 手动触发或等待定时任务
- [ ] ✅ UI可以看到后台任务
- [ ] ✅ 进度正常显示

**场景3: 任务取消**
- [ ] 启动任务
- [ ] 点击停止按钮
- [ ] ✅ 任务状态变为cancelled
- [ ] ✅ 执行器检测并停止

**场景4: 多用户/多标签页**
- [ ] 用户A提交任务
- [ ] 用户B打开页面
- [ ] ✅ 用户B可以看到任务
- [ ] ✅ 两个用户看到的进度一致

---

### ✅ Checkpoint 5: 集成测试通过

- [ ] 所有单元测试通过
- [ ] 所有集成测试通过
- [ ] 所有功能场景验证通过
- [ ] 运行命令：
  ```bash
  pytest tests/unit/test_unified_task_queue.py -v
  pytest tests/integration/test_redis_task_queue_integration.py -v
  pytest --cov=zservices/queue --cov-report=html
  ```
- [ ] 测试覆盖率 > 80%

---

## Phase 6: 清理和文档（Day 8）

### 6.1 代码清理

**删除无用测试文件：**
- [ ] 删除 `tests/unit/test_download_mixin.py`
- [ ] 删除 `tests/integration/test_async_download_handlers.py`

**删除无用脚本：**
- [ ] 删除 `tools/dev/monitor_download_status.py`
- [ ] 删除 `tools/analysis/snapshot_download_status.py`
- [x] （已清零删除）历史脚本：`scripts/ops/query_download_progress.py`
  - 替代：`zui/services/unified_status_query_service.query_download_progress()`（UI/服务）
  - 任务队列监控：`tools/checks/check_recent_tasks.py` / `tools/checks/check_task_detail.py`

**删除无用文档：**
- [ ] 删除 `docs/summary/async_download_implementation_summary.md`
- [ ] 删除 `docs/implementation/async_download_complete_20251104.md`
- [ ] 删除 `docs/analysis/download_implementation_analysis_20251104.md`

**更新测试文件：**
- [ ] 修订 `tests/integration/test_data_download_web_service_integration.py`
  - [ ] 删除Session State相关断言
  - [ ] 添加Redis任务队列断言

- [ ] 修订 `tests/contracts/test_download_entry_contract.py`
  - [ ] 更新契约测试

---

### 6.2 全局检查

**检查Session State清理：**
- [ ] 运行：`grep -r "session_state\[\"download_" zui/`
- [ ] ✅ 应该无输出

**检查内存队列清理：**
- [ ] 运行：`grep -r "_task_queue = deque" zservices/`
- [ ] ✅ 应该无输出

**检查废弃函数清理：**
- [ ] 运行：`grep -r "process_pending_tasks" zui/`
- [ ] ✅ 应该无输出
- [ ] 运行：`grep -r "check_download_completion" zui/`
- [ ] ✅ 应该无输出

---

### 6.3 创建新工具

- [x] 不再创建 `scripts/ops/redis_task_queue_monitor.py`（已选择 MongoDB；避免引入 scripts/ 假入口）
  - [ ] 查看任务队列状态
  - [ ] 查看运行中任务
  - [ ] 查看历史任务
  - [ ] 使用帮助

**验收：**
- [ ] 脚本可以正常运行
- [ ] 输出清晰易懂

---

### 6.4 文档更新

**更新README：**
- [ ] 更新 `README.md`
  - [ ] 添加Redis依赖说明
  - [ ] 更新架构图
  - [ ] 更新环境变量配置

**创建架构文档：**
- [ ] 创建 `docs/architecture/redis_task_queue_architecture.md`
  - [ ] 架构设计说明
  - [ ] 数据流图
  - [ ] Redis数据结构设计
  - [ ] API参考

**更新部署文档：**
- [ ] 更新 `docs/deployment/deployment_guide.md`（如果存在）
  - [ ] Redis配置说明
  - [ ] 环境变量配置

**创建迁移文档：**
- [ ] 创建 `docs/migration/session_state_to_redis_migration.md`
  - [ ] 迁移背景
  - [ ] 架构变更说明
  - [ ] 对开发者的影响

---

### ✅ Checkpoint 6: 清理完成

**清理验收：**
- [ ] ❌ 无Session State引用
- [ ] ❌ 无内存队列引用
- [ ] ❌ 无废弃函数引用
- [ ] ✅ 所有测试文件清理/更新完成
- [ ] ✅ 所有脚本清理/更新完成
- [ ] ✅ 所有文档清理/更新完成

**文档验收：**
- [ ] README更新完成
- [ ] 架构文档创建完成
- [ ] 所有公共API有文档

---

## 最终验收

### 功能验收

- [ ] ✅ UI触发下载正常
- [ ] ✅ 后台调度器触发正常
- [ ] ✅ 进度显示正常
- [ ] ✅ 任务取消正常
- [ ] ✅ 多用户/多标签页共享状态
- [ ] ✅ 任务持久化（重启后状态保持）

### 性能验收

- [ ] ✅ 任务提交延迟 < 100ms
- [ ] ✅ 状态查询延迟 < 50ms
- [ ] ✅ UI刷新延迟 < 200ms

### 代码质量验收

- [ ] ✅ 测试覆盖率 > 80%
- [ ] ✅ Ruff检查通过（0 error）
- [ ] ✅ Mypy检查通过（0 error）
- [ ] ✅ 所有公共API有文档

### 清理验收

- [ ] ✅ 无Session State引用
- [ ] ✅ 无内存队列引用
- [ ] ✅ 无废弃函数
- [ ] ✅ 测试文件清理完成
- [ ] ✅ 脚本清理完成
- [ ] ✅ 文档更新完成

---

## 项目完成标志

当所有上述检查项都标记为完成时，项目即认为成功完成。

**完成日期：** _____________
**完成人员：** _____________
**评审人员：** _____________

---

## 备注

_在实施过程中记录重要决策、问题和解决方案：_

### Day 1
-

### Day 2-3
-

### Day 4
-

### Day 5-6
-

### Day 7
-

### Day 8
-

---

**文档版本：** v1.0
**创建日期：** 2025-11-06
**最后更新：** _____________
