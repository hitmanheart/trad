# 文件路径：docs/architecture/SCHEDULER_GRADUAL_DELEGATION_GOVERNANCE.md
# 文件名：SCHEDULER_GRADUAL_DELEGATION_GOVERNANCE.md
# 文件职责：统一定义 DataUpdateScheduler 的渐进委托化治理方案与 Phase 1 核心拆分清单，避免把"继承层数多"误判为必须立即推倒重写的架构问题。

# Scheduler 渐进委托化治理方案（正式口径）

## 结论小结

- 目标：把 `DataUpdateScheduler` 的真实复杂度从"共享大 `self`"逐步收敛成"稳定入口 + 明确 owner 的委托对象"，而不是现在立刻把整套调度器推倒改成纯组合模式。
- 为什么要做：如果为了"类图更好看"直接大改调度器，最直接的后果不是代码风格变化，而是每日数据更新、训练排程、信号生成、交易计划导出链路可能回归，最后影响选股、训练节奏和交易准备质量。
- 做完如何判断有没有用：看 4 件事--`scheduler_core_mixin.py` 是否明显瘦身、共享状态是否有明确 owner、外部稳定入口是否不变、Docker 正式链路是否仍按原命令口径通过。

## 1）问题定性（纠偏后的正式说法）

- 当前 `DataUpdateScheduler` 的继承结构确实较长：
  - `DataUpdateScheduler`
  - `DataUpdateSchedulerCoreMixin`
  - `DataUpdateSchedulerHandlersMixin`
  - `DataUpdateSchedulerTrainingMixin`
  - `DataUpdateSchedulerSelectionMixin`
  - `DataUpdateSchedulerIOMixin`
  - `BaseTaskScheduler`
- 但当前的主要维护风险，不在"Mixin 数量本身"，而在：
  - `scheduler_core_mixin.py` 体量过大，承担了大量状态管理、任务注册、workflow 编排、调度启动逻辑；
  - 其他 mixin 对 `self` 的共享状态依赖较强（如 `completed_tasks`、`lock`、`config`、`_write_json`、`_json_safe`）；
  - 多个测试文件直接把 mixin 当作稳定测试入口，如果现在直接切纯组合，迁移成本会很高。
- 因此，正式问题表述应为：
  - `DataUpdateScheduler` 当前采用多继承组合壳；风险重点不是 MRO（方法解析顺序，人话：多个父类里到底先用谁的方法）本身，而是 `core` 过重、共享状态过多、跨 mixin 的隐式依赖较强。

## 2）当前结构 -> 目标结构

### 当前结构

- `scheduler.py`
  - 只做组合壳，对外提供稳定入口 `DataUpdateScheduler`
- `scheduler_core_mixin.py`
  - 持有绝大多数共享状态
  - 持有任务映射、调度启动、队列监控、workflow 创建等主逻辑
- `scheduler_handlers_mixin.py`
  - 负责数据更新类 handler
- `scheduler_training_mixin.py`
  - 已演化为"稳定入口 + thin wrapper（薄包装，人话：保留对外方法名，真正实现下沉）"
- `scheduler_selection_mixin.py`
  - 负责选股/信号/部分落盘辅助
- `scheduler_io_mixin.py`
  - 负责 JSON 安全序列化与写盘辅助

### 目标结构

- `scheduler.py`
  - 继续作为唯一稳定入口
- `scheduler_core_mixin.py`
  - 只保留最小调度壳与兼容 glue code（胶水代码，人话：把几个部件连起来的很薄逻辑）
- 新的委托对象 / service owner
  - `SchedulerStateService`
    - 负责队列状态、运行中任务、历史任务、pending workflow 任务
  - `SchedulerTaskRegistry`
    - 负责 `DataUpdateTaskType -> handler` 的映射构建
  - `SchedulerWorkflowFactory`
    - 负责 `daily_workflow / weekly_env_training_workflow / weekly_lgbm_training_workflow`
  - `SchedulerSelectionPersistenceService`
    - 负责 `stock_selection / signal_generation / trade_gate_post_signal` 的序列化与落盘
  - `SchedulerTrainingDispatcher`
    - 继续承接训练/证据类 wrapper，对接 `scheduler_training_mixin_modules/`

## 3）为什么不推荐现在直接改纯组合模式

- 当前没有看到复杂的 `super()` 级联调用。
  - 人话：虽然父类多，但没有明显出现"父类 A 调父类 B、再调父类 C"的隐蔽魔法链。
- 当前多继承更多是"按职责拆文件"，不是"多层行为魔法"。
- `scheduler_training_mixin.py` 已经在按"稳定入口 + 内部下沉"方向演进。
- `runner.py` 当前直接读取 `scheduler.task_queues / running_tasks / completed_tasks / pending_workflow_tasks`。
  - 人话：第一刀就算新增 state service，也必须保留这些旧属性别名，不能让执行链和测试同轮一起重写。
- 至少有一批测试直接依赖 mixin 本身：
  - `DataUpdateSchedulerTrainingMixin`
  - `DataUpdateSchedulerSelectionMixin`
  - `DataUpdateSchedulerHandlersMixin`
  - `DataUpdateSchedulerCoreMixin`
- 如果现在直接切成纯组合：
  - 会同时改类结构、测试宿主、依赖注入、导入入口；
  - 很容易出现"架构看起来更先进，但 daily_workflow 回归"的收益倒挂。

## 4）推荐方案（最省心）

### 方案 A：渐进委托化（推荐）

- 核心原则：
  - 保留 `DataUpdateScheduler` 外部类名与入口不变；
  - 保留现有 mixin 文件作为兼容 facade（外观层，人话：对外还是原来的样子）；
  - 真实复杂度逐步迁移到显式 delegate/service。
- 优点：
  - 不破坏现有导入路径；
  - 不要求一次性重写大量测试；
  - 更符合当前项目"最小可验证闭环优先"的阶段目标。
- 缺点：
  - 过渡期会同时存在 mixin facade 和 delegate 实现；
  - 代码在一段时间内不会"视觉上完全漂亮"。

### 方案 B：直接纯组合化（备选，不推荐当前执行）

- 核心原则：
  - 取消大部分 mixin；
  - `DataUpdateScheduler` 改为持有多个组件对象。
- 优点：
  - 理论上边界更清楚；
  - 后续新同学更容易理解 owner。
- 缺点：
  - 改动面大；
  - 会牵动测试、导入面、运行语义、初始化方式；
  - 当前收益不足以覆盖回归风险。

## 5）迁移动线（正式建议）

### Phase 1：先治理 `core`，不改外部入口

- 目标：
  - 缩小 `scheduler_core_mixin.py`
  - 把"共享状态"和"workflow 编排"分家
- 推荐先拆：
  - 任务状态与队列管理
  - 任务 handler 注册表
  - workflow 任务创建工厂
- 约束：
  - `scheduler.py` 的类签名不改；
  - 现有 mixin 测试入口继续可用；
  - 生产 Docker 命令口径不变。

### Phase 2：把低风险能力改成显式委托

- 优先级建议：
  - `scheduler_io_mixin.py`
  - `scheduler_selection_mixin.py` 的纯落盘/纯格式化部分
- 原因：
  - 这两类能力更接近"工具服务"，最容易先改出边界。

### Phase 3：把 workflow/registry 统一为 owner

- 推荐收口：
  - `_build_task_handlers`
  - `_create_daily_workflow`
  - `_create_weekly_env_training_workflow`
  - `_create_weekly_lgbm_training_workflow`
- 目标：
  - 让"任务怎么注册""任务 DAG 怎么组装"不再混在同一个大类里。

### Phase 4：最后再评估是否保留 mixin facade

- 只有满足以下条件，才讨论是否进一步弱化 mixin：
  - delegate owner 已稳定；
  - 关键路径测试都已迁移；
  - mixin 对外测试入口已不再高频使用；
  - Docker 正式链路至少连续两轮变更无回归。

## 6）契约优先（Contract First）

### 稳定不变的外部契约

- `zservices.jobs.data_update_scheduler.scheduler:DataUpdateScheduler`
- `zservices.jobs.data_update_scheduler.__init__` 暴露的：
  - `DataUpdateScheduler`
  - `DataUpdateSchedulerConfig`
  - 进程内注册/获取接口
- 常驻启动入口：
  - `python -m zservices.jobs.data_update_scheduler`

### 迁移期允许变化的内部实现

- mixin 内部可以把具体逻辑改成委托对象调用
- `scheduler_training_mixin_modules/` 可以继续扩展
- 只要外部路径和正式任务语义不变，内部 owner 可以重排

### 明确禁止

- 禁止一次性把整个 scheduler 改成纯组合并同时改掉外部入口
- 禁止让 UI / tool / test 绕过 `DataUpdateScheduler` 另起第二套正式调度器
- 禁止为了让测试更容易写，而改变正式 workflow 语义

## 7）风险清单

### 短期风险

- 队列状态 owner 拆错：
  - 可能造成任务重复执行、卡住或依赖顺序失真
- workflow 工厂拆错：
  - 可能造成 `daily_workflow` 少任务、重复任务、依赖丢失
- handler 注册表拆错：
  - 可能造成任务类型映射错误，直接影响数据更新和训练任务是否真正执行

### 长期风险

- 如果继续只拆文件不拆 owner：
  - `core` 会继续膨胀
  - "看似分模块、实际全靠共享 self" 的问题会继续累积
- 如果过早追求纯组合：
  - 会把大量精力花在迁移测试和兼容入口，而不是提升真实业务质量

## 8）停止条件

- 当以下 4 项同时满足，当前阶段治理可以停止：
  - `scheduler_core_mixin.py` 明显瘦身，核心共享状态 owner 清楚
  - `selection/io/workflow` 至少有一类已迁入显式 delegate
  - 正式外部入口未改变
  - Docker 正式关键链路未回归

## 9）正式验收口径

- 单元测试：
  - 现有 mixin 直测入口继续通过，或有明确迁移替代
- 关键路径测试：
  - `daily_workflow`
  - `stock_price_update` 后置同步
  - `training_schedule_runner`
  - `signal_generation / trader_plan_export`
- Docker 验收（正式口径）：
  - 必须在容器内验证，不认宿主机直跑结果
  - 长跑 / 重 I/O 优先 `scheduler_iofast`
  - 正式调度收件入口仍是 `scheduler`

## 10）Phase 1 核心拆分清单

- 本轮范围（强约束）
  - 只治理 `zservices/jobs/data_update_scheduler/scheduler_core_mixin.py`
  - 允许配套新增最小 delegate / service 文件
  - 不改 `scheduler.py` 类签名
  - 不改 `DataUpdateScheduler` 对外 import 路径
  - 不改正式任务类型 `DataUpdateTaskType`
  - 不改 Docker 正式命令口径
- 推荐新增的内部 owner
  - `scheduler_task_state_service.py`
  - `scheduler_task_registry.py`
  - `scheduler_workflow_factory.py`
- 对外契约必须保持不变
  - `DataUpdateScheduler()`
  - `create_task(...)`
  - `cancel_task(...)`
  - `get_task_status(...)`
  - `list_tasks(...)`
  - `_create_daily_workflow(...)`
  - `_create_training_schedule_tasks(...)`
  - `_create_weekly_env_training_workflow(...)`
  - `_create_weekly_lgbm_training_workflow(...)`
- 建议实施顺序
  - 子阶段 A：先拆任务状态 owner
    - `create_task / cancel_task / get_task_status / get_task_snapshot / list_tasks / _task_to_dict / _persist_task_history / clear_task_history`
  - 子阶段 B：再拆 task registry
    - `_build_task_handlers`
  - 子阶段 C：最后拆 workflow factory
    - `_create_daily_workflow`
    - `_create_training_schedule_tasks`
    - `_create_weekly_env_training_workflow`
    - `_create_weekly_lgbm_training_workflow`
    - `_trigger_dependent_tasks`
    - `_is_task_completed`
- 强兼容约束
  - 即使引入 `task state service`，也必须继续在 scheduler 实例上暴露：
    - `task_queues`
    - `running_tasks`
    - `completed_tasks`
    - `pending_workflow_tasks`
  - 原因：`runner.py`、helper 和现有测试当前都直接消费这些属性。

## 11）本轮治理结论（可直接给未来开发者）

- 当前不建议把"5 个 Mixin + 1 个基类"直接判定为必须推倒重写的问题。
- 当前最值得做的，不是"先去掉多继承"，而是"先拆掉 `core` 的共享状态和编排复杂度"。
- 后续任何 scheduler 治理任务，默认先走：
  - 文档补契约
  - 渐进委托化
  - Docker 正式链路验收
- 除非已有充分证据证明：
  - mixin 入口已成为主要回归来源，
  - 或 MRO 已经造成真实线上行为歧义，
  - 否则不建议直接推动纯组合重构。
