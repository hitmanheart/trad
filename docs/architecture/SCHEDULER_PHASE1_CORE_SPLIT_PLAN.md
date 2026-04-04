# 文件路径：docs/architecture/SCHEDULER_PHASE1_CORE_SPLIT_PLAN.md
# 文件名：SCHEDULER_PHASE1_CORE_SPLIT_PLAN.md
# 文件职责：把 DataUpdateScheduler 的 Phase 1（仅治理 scheduler_core_mixin）拆分方案写成可执行清单，供后续最小入侵实施。

# Scheduler Phase 1：`scheduler_core_mixin` 最小拆分清单（正式口径）

## 结论小结

- 目标：第一刀只治理 `scheduler_core_mixin.py`，把“最重的共享状态 + 任务注册 + workflow 组装”拆成更清楚的 owner（归属模块），但不改 `DataUpdateScheduler` 的正式入口和类签名。
- 为什么要做：如果继续把队列状态、任务映射、workflow 组装、调度启动都塞在一个大文件里，后面每次改 daily_workflow、训练排程或信号导出，都容易误伤正式链路，最终影响选股节奏、训练节奏和交易准备质量。
- 做完如何判断有没有用：看 5 件事——`scheduler_core_mixin.py` 是否明显瘦身、任务状态 owner 是否清楚、workflow 组装是否单独收口、现有 mixin 测试是否继续可跑、Docker 正式链路是否不回归。

## 1）本轮范围（强约束）

- 只允许治理：
  - `zservices/jobs/data_update_scheduler/scheduler_core_mixin.py`
  - 与它直接配套的新 delegate / service 文件
  - 必要的最小测试补充
- 本轮禁止：
  - 改 `zservices/jobs/data_update_scheduler/scheduler.py` 的类签名
  - 改 `DataUpdateScheduler` 的对外 import 路径
  - 改 `scheduler_training_mixin.py` 的对外 wrapper 口径
  - 改正式任务类型 `DataUpdateTaskType`
  - 改 Docker 正式命令口径

## 2）Step 1：需求理解

- 业务目标：
  - 降低后续修改 daily_workflow / 周训 workflow / task registry 时的误伤概率。
- 影响模块：
  - `scheduler_core_mixin.py`
  - `tests/unit/test_scheduler_training_schedule_tasks.py`
  - `tests/zservices/jobs/test_scheduler_helpers.py`
  - 其他直接依赖 `DataUpdateSchedulerCoreMixin` 的测试
- 输入输出：
  - 输入：当前大而全的 core mixin
  - 输出：更明确的 owner 边界，但对外行为不变
- 与长期演化关系：
  - 这是 `Scheduler` 渐进委托化的第一刀，不是最终形态

## 3）Step 2：方案对比

### 推荐方案（最省心）

- 保留 `DataUpdateSchedulerCoreMixin` 作为 facade（兼容外壳，人话：外部看上去还是这个类）
- 新增 3 个内部 owner：
  - `scheduler_task_state_service.py`
  - `scheduler_task_registry.py`
  - `scheduler_workflow_factory.py`
- `scheduler_core_mixin.py` 改为：
  - 初始化共享 state owner
  - 委托任务注册表构建
  - 委托 workflow 工厂创建 DAG
  - 继续保留最小兼容方法名

### 备选方案（更强但更复杂）

- 直接把 `core_mixin` 改成一个大 composition root（组合根，人话：自己持有所有组件并直接调）
- 缺点：
  - 会更快逼近“纯组合化”；
  - 测试和兼容层一起动，第一刀风险太大

## 4）Step 3：关键确认点

- 当前已确认：
  - 本轮只写计划文档，不直接改代码
  - 第一刀不碰正式入口，不碰 task type，不碰容器命令
- 后续代码实施前必须再确认：
  - 是否接受新增 3 个内部文件
  - 是否接受补少量针对性测试

## 5）Step 4：反脑裂调研

- 检索关键词：
  - `DataUpdateSchedulerCoreMixin`
  - `_build_task_handlers`
  - `_create_daily_workflow`
  - `_create_training_schedule_tasks`
  - `_create_weekly_env_training_workflow`
  - `_create_weekly_lgbm_training_workflow`
  - `pending_workflow_tasks`
  - `running_tasks`
  - `completed_tasks`
- 关键命中摘要：
  - `scheduler_core_mixin.py` 同时承担初始化、任务注册、调度启动、队列监控、workflow 组装、任务历史落盘等多类职责。
  - `scheduler_core_mixin.py` 是当前体量和共享状态最多的文件，是第一刀最合理的治理点。
  - `runner.py` 直接操作 `scheduler.task_queues / running_tasks / completed_tasks / pending_workflow_tasks`，说明 Phase 1 不能要求 runner 同轮一起改接口。
  - `tests/unit/test_scheduler_training_schedule_tasks.py` 直接依赖 core mixin，说明第一刀必须保留兼容方法名。
  - `tests/zservices/jobs/test_scheduler_helpers.py` 会直接实例化 `DataUpdateScheduler`，说明 workflow 语义不能随意变。
  - `scheduler_training_mixin.py` 已经是“稳定入口 + thin wrapper”，当前不是第一刀收益最高的地方。
- 结论：
  - 本轮是**扩展 owner / 拆分职责**，不是替换正式入口，也不是重写 scheduler。

## 6）Step 5：契约优先（Contract First）

### 对外契约必须保持不变

- `DataUpdateScheduler()`
- `DataUpdateSchedulerCoreMixin.create_task(...)`
- `DataUpdateSchedulerCoreMixin.cancel_task(...)`
- `DataUpdateSchedulerCoreMixin.get_task_status(...)`
- `DataUpdateSchedulerCoreMixin.list_tasks(...)`
- `DataUpdateSchedulerCoreMixin._create_daily_workflow(...)`
- `DataUpdateSchedulerCoreMixin._create_training_schedule_tasks(...)`
- `DataUpdateSchedulerCoreMixin._create_weekly_env_training_workflow(...)`
- `DataUpdateSchedulerCoreMixin._create_weekly_lgbm_training_workflow(...)`

### 新内部 owner 的建议契约

- `scheduler_task_state_service.py`
  - `build_initial_state(...)`
  - `create_task_record(...)`
  - `cancel_task(...)`
  - `get_task_status(...)`
  - `list_tasks(...)`
  - `persist_task_history(...)`
  - `clear_task_history(...)`
- `scheduler_task_registry.py`
  - `build_task_handlers(host) -> dict[DataUpdateTaskType, callable]`
- `scheduler_workflow_factory.py`
  - `create_daily_workflow(host) -> dict[str, DataUpdateTask]`
  - `create_weekly_env_training_workflow(host) -> dict[str, DataUpdateTask]`
  - `create_weekly_lgbm_training_workflow(host) -> dict[str, DataUpdateTask]`
  - `create_training_schedule_tasks(host, ...) -> int`

## 7）Step 6：集成设计

### 计划修改文件

- `zservices/jobs/data_update_scheduler/scheduler_core_mixin.py`
  - 原有职责：
    - 初始化 scheduler 状态
    - 构建 task handler 映射
    - 启动 APScheduler
    - 处理队列监控
    - 管理任务状态与历史
    - 组装 daily / weekly workflow
  - 修改原因：
    - 当前职责过多，真实复杂度过重

- `zservices/jobs/data_update_scheduler/scheduler_task_state_service.py`（计划新增）
  - 目标职责：
    - 统一 owner：`task_queues / running_tasks / completed_tasks / pending_workflow_tasks`

- `zservices/jobs/data_update_scheduler/scheduler_task_registry.py`（计划新增）
  - 目标职责：
    - 从 `task_type` 到 handler 的映射收口

- `zservices/jobs/data_update_scheduler/scheduler_workflow_factory.py`（计划新增）
  - 目标职责：
    - 收口 daily / weekly workflow 的 DAG 组装

- `tests/unit/test_scheduler_training_schedule_tasks.py`
  - 原有职责：
    - 验证训练 schedule 与周度 workflow 创建逻辑
  - 修改原因：
    - 后续需要补 owner 委托后的回归保护

- `tests/zservices/jobs/test_scheduler_helpers.py`
  - 原有职责：
    - 验证 scheduler helper / workflow / selection 相关行为
  - 修改原因：
    - 后续需要保证 `DataUpdateScheduler` 外部行为不变

### 依赖注入方式

- 不引入新的全局单例
- 不在生产代码里直接 `new` 第二套 scheduler
- 允许在 `DataUpdateSchedulerCoreMixin.__init__` 内初始化内部 service owner，并挂到受控私有字段：
  - `self._task_state_service`
  - `self._task_registry`
  - `self._workflow_factory`
- 强兼容约束：
  - 即使引入 `task state service`，也必须继续在 scheduler 实例上暴露
    - `task_queues`
    - `running_tasks`
    - `completed_tasks`
    - `pending_workflow_tasks`
  - 原因：`runner.py`、helper、现有测试当前都直接消费这些属性。

### 清理/替换策略

- 不删除现有 mixin
- 不删除现有测试宿主
- 先委托，再考虑后续逐步清理老实现

## 8）建议的实施顺序（可执行）

### 子阶段 A：先拆任务状态 owner

- 从 `scheduler_core_mixin.py` 抽离：
  - `create_task`
  - `cancel_task`
  - `get_task_status`
  - `get_task_snapshot`
  - `list_tasks`
  - `_task_to_dict`
  - `_persist_task_history`
  - `clear_task_history`
- 原因：
  - 这是共享状态最重、最容易出“看起来改小逻辑，实际动到核心状态”的区域

### 子阶段 B：再拆 task registry

- 从 `scheduler_core_mixin.py` 抽离：
  - `_build_task_handlers`
  - 业务 handler 映射表构建
- 原因：
  - 任务注册是天然 registry 逻辑，不应继续塞在 core 初始化里

### 子阶段 C：最后拆 workflow factory

- 从 `scheduler_core_mixin.py` 抽离：
  - `_create_daily_workflow`
  - `_create_training_schedule_tasks`
  - `_create_weekly_env_training_workflow`
  - `_create_weekly_lgbm_training_workflow`
  - `_trigger_dependent_tasks`
  - `_is_task_completed`
- 原因：
  - 这部分最接近编排层，应该与任务状态 owner 明确协作，而不是继续糅合在一个文件里

## 9）测试清单（正式口径）

### 单元测试

- 必保留：
  - `tests/unit/test_scheduler_training_schedule_tasks.py`
  - `tests/zservices/jobs/test_scheduler_helpers.py`
- 建议新增：
  - `scheduler_task_state_service` 针对任务状态 owner 的纯单测
  - `scheduler_task_registry` 针对 task_type 映射的纯单测
  - `scheduler_workflow_factory` 针对 daily/weekly DAG 输出的纯单测

### 关键路径测试

- `daily_workflow` 创建后：
  - 起点任务仍是 `STOCK_PRICE`
  - `TRADER_PLAN_EXPORT` 仍在 `STOCK_SELECTION` 之后
  - `SIGNAL_GENERATION` 仍依赖 `D1D2_EVIDENCE_CHECK`
- `weekly_env_training_workflow`：
  - 仍保持 `market_env -> sector_env -> training_schedule_runner` 串行
- `weekly_lgbm_training_workflow`：
  - 仍保持 `stock_behavior_weekly_prepare -> lgbm_weekly_training` 串行

### Docker 验收

- 必须在 Docker 容器内验证，不认宿主机结果
- 正式建议命令口径：
  - `docker compose --project-directory G:\\gp\\trad -f G:\\gp\\trad\\docker-compose.yml exec -T scheduler_iofast sh -lc "cd /app && python -m pytest --no-cov tests/unit/test_scheduler_training_schedule_tasks.py tests/zservices/jobs/test_scheduler_helpers.py -q"`
- 若后续实施触及正式调度链路，还必须补：
  - `scheduler` 容器内针对 `DataUpdateScheduler` 的最小 smoke 验证

## 10）停止条件

- 当以下条件同时满足，可认为 Phase 1 完成：
  - `scheduler_core_mixin.py` 不再同时承担任务状态 owner、registry、workflow 组三类重职责
  - `DataUpdateScheduler` 外部类签名与正式入口不变
  - 现有核心测试继续通过
  - Docker 正式链路未出现任务创建顺序回归

## 11）不做清单（防止过度施工）

- 本轮不做：
  - 不把 `handlers/training/selection/io` 一并重构
  - 不引入新的跨进程队列方案
  - 不修改 task request inbox 契约
  - 不变更 `scheduler` / `scheduler_iofast` 容器路由规则
  - 不把 `DataUpdateScheduler` 直接改成纯组合类

## 12）给未来执行者的一句话

- 第一刀只拆 `core`，先让“谁管状态、谁管注册、谁管 workflow”清楚起来；别一上来就追求“去掉所有 Mixin”，那样最容易把正式调度主链拆坏。

## 13）Phase 1.5：`create_task` 参数契约补充

- 发现的历史问题：
  - `scheduler_core_mixin.create_task(...)` 早期存在 `task_params = _TASK_TYPE_PARAMS.get(...).copy()` 逻辑；
  - 但这些参数在旧实现里没有真正写入 `DataUpdateTask`，导致调度默认参数“看起来有配置，实际未生效”。
- 正式修订口径：
  - `DataUpdateScheduler.create_task(..., metadata=..., **kwargs)` 中：
    - 属于 `DataUpdateTask` 顶层字段的参数（如 `max_retries`、`scheduled_at` 等）应写入任务对象本身；
    - 其他非顶层字段参数，应合并进 `task.metadata`；
    - 显式传入的 `metadata` 优先级高于 task type 默认参数。
- 人话解释：
  - `task_defs.py` 里的 `data_type / use_full_market / description` 这类内容，本质上是“任务说明和执行上下文”，应该进 `metadata`，方便 handler、审计和历史回放统一读取。
- 验收口径：
  - 通过 `create_task(..., **_TASK_TYPE_PARAMS[task_type])` 创建出的任务，历史 JSON 中必须能看到这些字段；
  - 若显式传入 `metadata={"description": "xxx"}`，应覆盖默认 `description`；
  - 若显式传入 `max_retries=2`，任务对象上的 `max_retries` 必须真实变为 `2`。
