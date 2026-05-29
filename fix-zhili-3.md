# 文件路径：fix-zhili-3.md
# 文件名：fix-zhili-3.md
# 文件职责：记录项目中值得单独治理的历史包袱/职责混杂点，并给出多轮审核前的最小修订建议与边界。

# 历史包袱与职责治理建议（第 3 轮候选）

## 0. 文档边界

- 本文档是治理候选清单，不是正式 SSOT，不直接授权代码改造。
- 本文档只回答：
  - 哪些点值得单独修；
  - 为什么值得修；
  - 为什么不建议现在顺手改；
  - 后续若立项，建议怎么最小化推进。
- 本文档不替代：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - 当前正式阶段文档
- 若后续决定正式实施，必须先再次核对：
  - `DESIGN.md`
  - `AGENTS.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - 对应专题的生产者 / 消费者 / 回滚 / Docker 验证口径

## 1. 结论

- 当前仓库剩余问题里，确实有几类“平时不会顺手收，但值得单独修”的历史包袱。
- 推荐单独立项的，不是全仓大重构，而是 `2-3` 个边界相对清楚、长期收益明确的专题。
- 当前最值得优先记录和后续审核的专题：
  - `P1`：数据操作治理触发层职责过载；
  - `P2`：统一下载核心职责过载；
  - `P3`：策略 lane 选股函数的 defensive / 诊断 / 评分逻辑混杂。
- 其中：
  - `P1/P2` 适合先做文档化和局部拆边界设计；
  - `P3` 有真实价值，但更接近正式选股行为，审核门槛应更高。
- 当前默认排序保持：
  - `P1 > P2 > P3`
- 排序说明：
  - `P1` 排在 `P2` 前面，主要因为首轮风险更可控、适合先做只读梳理；
  - 这不代表 `P2` 的体量或结构压力更小，`P2` 实际上是更重的中心文件，只是首轮更不适合先动。
- 当前默认边界保持收紧：
  - `P1` 首轮只看 `adapter + orchestration_mixin`；
  - `P2` 首轮优先从 metadata / helper 同层收口起步，不碰正式下载语义；
  - `P3` 当前先保留观察，不默认进入下一轮执行。
- 当前最新实施状态（2026-05-28）：
  - `P1-M1` 已完成：`_generate_recommendations()` 内部统计已收口为局部 helper；
  - `P1-M2` 已完成：adapter 的重复治理包装已收口为同层 helper；
  - `P2-M1` 已完成第一步：metadata 更新前的 payload 组装已收口为同层 helper；
  - `P3` 已完成两张零行为小卡：
    - `stable / trend / opportunistic` 共有 diagnostics 组装 helper；
    - `stable / trend / opportunistic` 共有 finalize 收尾 helper；
    - `stable / trend` 共用 `local_feats` 规范化 helper；
    - `stable / trend / opportunistic` 共用 `data_mode` 解析 helper；
    - `stable` score_row 分支决策 helper；
    - `trend` score_row 分支决策 helper；
  - `P3` 除既有 `explorer` 局部治理和上述零行为 helper 收口外，当前未进入新的正式选股语义整理。

## 2. 当前判断

- 这里说的“历史包袱重、职责混杂”，不是单指代码长，也不是单指风格不好。
- 这里主要指：
  - 一个文件同时承担多种职责；
  - 主逻辑、fallback、诊断、审计、适配、兼容逻辑混在一起；
  - 出错时很难判断是接线问题、数据问题、还是业务允许的 best-effort；
  - 后续做异常收窄、单测补强、消费者核对时，成本会明显变高。
- 这类点不一定马上造成生产事故，但会持续放大：
  - 误吞真实错误；
  - 修改时不敢动；
  - 测试只证明局部，不证明真实边界；
  - 后续再治理时越拖越贵。

## 3. 专题 P1：数据操作治理触发层职责过载

### 3.1 候选文件

- `zservices/governance/adapters/data_operation_service_adapter.py`
- `zservices/data/data_operation_service_orchestration_mixin.py`
- 可联动观察：
  - `zservices/governance/service_factory.py`
  - `zservices/governance/service_orchestrator.py`
- 首轮执行边界：
  - 只允许梳理 `data_operation_service_adapter.py` 与 `data_operation_service_orchestration_mixin.py`
  - `service_factory.py`、`service_orchestrator.py` 仅保留为联动观察，不默认纳入首轮任务

### 3.2 当前现象

- `data_operation_service_adapter.py` 同时承担：
  - 服务延迟初始化；
  - 生命周期管理；
  - 健康检查；
  - metrics 统计；
  - 审计记录；
  - 对底层数据操作服务的治理包装。
- `data_operation_service_orchestration_mixin.py` 同时承担：
  - unified download 触发；
  - 多数据类型 gap analysis 编排；
  - 推荐文案生成；
  - 历史记录查询；
  - task/queue 侧协同。
- 结果是“治理包装层”和“业务编排层”边界偏糊。

### 3.3 真实风险

- 初始化失败、业务失败、健康检查失败，容易都落成“服务失败”这一层，诊断颗粒度不足。
- adapter 层与 orchestration 层都在做“包装 + 解释 + 返回结果整形”，后续容易重复改同一类语义。
- 继续在这层做 `except Exception` 治理时，容易只收窄表面异常，收不清真正职责边界。

### 3.4 为什么值得单独修

- 这是数据下载/数据治理入口附近的长期骨架问题。
- 不处理边界，后续：
  - 异常收窄会越来越难；
  - 健康检查和业务编排会继续互相污染；
  - adapter 很容易继续长成“什么都接一点”的层。
- 这类修订的收益，不在于立刻减少多少行代码，而在于让后续治理有清晰落点。

### 3.5 为什么不建议现在顺手改

- 这层已经接近现有数据操作正式入口。
- 近期已经多轮治理过相关文件；如果顺手继续改，很容易把“异常收窄任务”升级成“治理层重排”。
- 一旦动到返回结构、初始化时机、健康检查口径，就不再是低风险小修。

### 3.6 推荐的最小修订方向

- 先不改调用入口，只做同层收边界：
  - adapter 只保留治理包装、生命周期、健康检查、metrics；
  - orchestration 只保留业务编排和结果聚合；
  - 推荐文案生成、只读摘要生成，优先下沉为局部 helper，不再继续堆在主 mixin。
  - 首个明确收口对象可优先指向 `_generate_recommendations()` 这类只读建议生成段。
- 不新增第二套服务主链，不改变现有 façade / adapter 的正式入口名义。
- 首轮目标固定为只读梳理，不直接做结构迁移。
- 首轮“切片草案”最小产出物固定为：
  - 一张职责分段表；
  - 一张返回结构与消费者对应表；
  - 一张失败类型归类表；
  - 一条最小回滚说明。

### 3.7 审核时必须先问的问题

- 哪些返回结构已经被 UI / service / test 依赖？
- adapter 初始化失败与业务执行失败，是否需要更清晰地区分状态？
- 推荐文案是否真有稳定消费者，还是临时历史遗留？
- 拆边界后，是否需要同步 contract test 或最小 smoke test？
- 若只做结构收边界，能否在固定 fake service / 固定返回样本下证明返回主结构不变？

### 3.8 P1 只读细化卡

#### 3.8.1 职责分段表

- `data_operation_service_adapter.py`
  - `__init__ / _service_config / _metrics`
    - 适配器配置与运行指标持有层
  - `_get_service / _initialize_service`
    - 延迟初始化、初始化状态校验、初始化失败留痕
  - `_perform_health_check`
    - 治理健康检查汇总层
  - `trigger_full_load_async / trigger_incremental_update_async / trigger_unified_download`
    - 治理包装后的调用入口层
  - `check_data_status / check_task_status / stop_task_manager`
    - 治理包装后的只读状态与任务控制层
  - `_update_metrics / get_metrics / shutdown / _perform_shutdown`
    - 指标维护与生命周期收尾层
- `data_operation_service_orchestration_mixin.py`
  - `trigger_unified_download`
    - unified download 业务编排入口
  - `orchestrate_multi_type_data_download`
    - 多数据类型缺口分析与汇总编排入口
  - `_generate_recommendations`
    - 只读建议文案生成层
  - `orchestrate_unified_data_analysis_and_download`
    - 旧兼容入口 / 历史编排包装层
  - `get_operation_history`
    - Mongo 审计历史查询层

#### 3.8.2 返回结构与消费者对应表

- 当前说明：
  - 本表当前只记录已知主消费者，不承诺穷举完毕。
  - 进入实施前，必须用 `rg` 刷新一次真实调用面，至少覆盖：
    - `rg -n "trigger_unified_download\\(" zservices tests`
    - `rg -n "orchestrate_multi_type_data_download\\(" zservices tests`
    - `rg -n "get_operation_history\\(" zservices tests`
- 当前轮 `rg` 刷新结果摘要：
  - `trigger_unified_download(`
    - `zservices/data/data_operation_service.py`
    - `zservices/governance/adapters/data_operation_service_adapter.py`
    - `tests/integration/test_data_operation_service_unified.py`
  - `orchestrate_multi_type_data_download(`
    - `zservices/jobs/unified_data_download_job.py`
  - `get_operation_history(`
    - 当前未发现额外下游调用命中，暂仅保留为只读查询入口
- `adapter.trigger_unified_download(...) -> dict`
  - 主要字段：
    - `success`
    - `message`
    - `dry_run`
    - `trace_id`
    - 透传底层结果的若干字段
  - 上游生产者：
    - `DataOperationServiceAdapter`
  - 下游直接消费者：
    - 治理层调用方
    - 通过 `service_factory.py` 创建的服务实例
  - 间接消费者：
    - 依赖 `DataOperationService` 统一下载返回结构的上层治理/运行入口
- `mixin.trigger_unified_download(...) -> dict`
  - dry-run 典型字段：
    - `success`
    - `action`
    - `message`
    - `dry_run`
    - `stock_analysis`
    - `fund_analysis`
    - `index_analysis`
    - `trace_id`
  - execute 典型字段：
    - `success`
    - `action`
    - `message`
    - `dry_run`
    - `stock_result`
    - `fund_result`
    - `index_result`
    - `trace_id`
  - 直接消费者：
    - `DataOperationService`
    - `tests/integration/test_data_operation_service_unified.py`
    - 适配器 `trigger_unified_download`
- `mixin.orchestrate_multi_type_data_download(...) -> dict`
  - 主要字段：
    - `success`
    - `analysis_results`
    - `summary`
    - `gate_summary`
    - `recommendations`
    - `timestamp`
  - 直接消费者：
    - `zservices/jobs/unified_data_download_job.py`
- `mixin.get_operation_history(...) -> list[dict]`
  - 主要字段：
    - `id`
    - `timestamp`
    - `operation`
    - `stage`
    - `event`
    - `trace_id`
    - `level`
    - `data`
  - 直接消费者：
    - 审计历史读取场景
    - 可能的 UI / 诊断读板入口
- 实施前强约束：
  - 若 `rg` 刷新结果显示新增消费者，必须先回写本表，再允许进入下一阶段。

#### 3.8.3 失败类型归类表

- 适配器初始化失败
  - 位置：
    - `_get_service`
    - `_initialize_service`
  - 当前语义：
    - 记录审计
    - 在 `_get_service` 中包装为 `RuntimeError` 抛出
    - 在 `_initialize_service` 中转为 `False`
  - 本轮统一判断：
    - 保持现状，不作为 `P1` 首轮统一对象
- 治理包装调用失败
  - 位置：
    - `trigger_full_load_async`
    - `trigger_incremental_update_async`
    - `trigger_unified_download`
    - `check_data_status`
    - `check_task_status`
    - `stop_task_manager`
  - 当前语义：
    - 记录 metrics / audit
    - 多数接口继续抛出异常
  - 本轮统一判断：
    - 保持“治理层可抛出”的大方向不变，只观察重复包装模板
- 编排层业务失败
  - 位置：
    - `mixin.trigger_unified_download`
    - `mixin.orchestrate_multi_type_data_download`
    - `mixin.orchestrate_unified_data_analysis_and_download`
  - 当前语义：
    - 不抛出到外层
    - 返回 `success=False` 字典
    - 保留 `error` 或 `message`
  - 本轮统一判断：
    - 这是后续最值得观察一致性的对象，但不在当前轮直接统一返回语义
- 只读历史查询失败
  - 位置：
    - `mixin.get_operation_history`
  - 当前语义：
    - `ValueError` 直接抛出
    - 其他可恢复异常记录日志后返回空列表
  - 本轮统一判断：
    - 保持 best-effort 现状，不作为当前首轮整理目标

#### 3.8.4 最小回滚说明

- P1 首轮若仅做只读梳理或文档化，不需要代码回滚。
- P1 后续若进入同层收边界的小步实现，最小回滚口径应固定为：
  - 不改对外入口函数名；
  - 不改返回主结构字段名；
  - 不改 `DataOperationService` 作为统一对外 import surface 的事实；
  - 若某次 helper 下沉引起返回结构、审计口径或健康检查口径偏移，应整批回退该次同层整理，不连带扩散到 `service_factory.py` / `service_orchestrator.py`。

### 3.9 P1 切片草案

#### 3.9.1 adapter 候选切片

- `A1 初始化与实例获取段`
  - 当前包含：
    - `_load_data_operation_service_class`
    - `_get_service`
    - `_initialize_service`
  - 目标职责：
    - 延迟初始化
    - 初始化状态校验
    - 初始化失败包装与审计
  - 当前建议：
    - 先保持聚合，不拆跨文件
    - 允许未来在同文件内下沉为局部 helper
- `A2 治理包装调用段`
  - 当前包含：
    - `trigger_full_load_async`
    - `trigger_incremental_update_async`
    - `trigger_unified_download`
    - `check_data_status`
    - `check_task_status`
    - `stop_task_manager`
  - 目标职责：
    - 调底层 service
    - 做 audit / metrics / trace 包装
    - 保持适配器层入口语义稳定
  - 当前建议：
    - 这是 adapter 内首轮最适合做同层收边界的区域
    - 优先抽取重复的“开始审计 / 调用 / 结束审计 / 失败审计”模板段
- `A3 指标与生命周期段`
  - 当前包含：
    - `_update_metrics`
    - `get_metrics`
    - `shutdown`
    - `_perform_shutdown`
  - 目标职责：
    - 指标维护
    - 生命周期结束
    - 资源引用释放
  - 当前建议：
    - 保持独立，不与 `A2` 混改
    - 后续若整理，可优先统一 shutdown 语义，避免 `shutdown` 与 `_perform_shutdown` 双处留痕漂移
- `A4 健康检查段`
  - 当前包含：
    - `_perform_health_check`
  - 目标职责：
    - 聚合初始化状态、数据状态、任务状态
  - 当前建议：
    - 暂不拆散
    - 先把它明确视为“汇总层”，不要再往里面继续塞业务探测

#### 3.9.2 orchestration_mixin 候选切片

- `O1 unified download 编排段`
  - 当前包含：
    - `trigger_unified_download`
  - 目标职责：
    - 统一触发 stock / fund / index 下载
    - 汇总 dry-run / execute 两种返回
    - 打审计日志
  - 当前建议：
    - 保持为单独入口
    - 首个局部收口对象优先放在只读建议与汇总模板，不先动下载调用顺序
- `O2 多类型 gap analysis 汇总段`
  - 当前包含：
    - `orchestrate_multi_type_data_download`
  - 目标职责：
    - 多类型缺口分析
    - summary / gate_summary 汇总
    - recommendations 接线
  - 当前建议：
    - 这是 mixin 中最重的业务编排段
    - 首轮只适合切“汇总”和“建议生成”边界，不改具体分析调用
- `O3 只读建议生成段`
  - 当前包含：
    - `_generate_recommendations`
  - 目标职责：
    - 根据分析结果生成建议文案
  - 当前建议：
    - 这是 `P1` 首个最适合收口的段
    - 因为它只读、低耦合、可单独验证、最不容易碰正式行为
- `O4 兼容编排段`
  - 当前包含：
    - `orchestrate_unified_data_analysis_and_download`
  - 目标职责：
    - 向后兼容旧入口
    - 复用统一状态分析服务
  - 当前建议：
    - 保持兼容入口定位
    - 不在 `P1` 首轮去调整其返回结构
- `O5 审计历史查询段`
  - 当前包含：
    - `get_operation_history`
  - 目标职责：
    - 读 Mongo 审计日志
    - 输出前端/诊断可消费的历史列表
  - 当前建议：
    - 保持只读 best-effort 语义
    - 暂不与 `O1/O2` 混做

#### 3.9.3 首轮可动 / 不可动边界

- 首轮可优先观察或准备下沉的段：
  - `O3` 只读建议生成段
  - `A2` 中重复的治理包装模板
  - `O2` 中 summary / gate_summary / recommendations 的汇总拼装段
- 首轮收口顺序建议：
  - 第一收口对象：`O3`
  - 第二收口对象：`A2` 中重复治理包装模板
- 首轮暂不建议动的段：
  - `A1` 初始化与实例获取段
  - `A4` 健康检查汇总段
  - `O1` 下载调用顺序与 dry-run / execute 主分支
  - `O4` 兼容入口返回结构
  - `O5` Mongo 历史查询 best-effort 语义

#### 3.9.3A P1 已实施记录（2026-05-28）

- `P1-M1 / O3`
  - 已在 `zservices/data/data_operation_service_orchestration_mixin.py` 落地；
  - 把 recommendations 所需统计抽为局部 helper；
  - 不改建议文案、不改返回列表顺序、不改主流程。
- `P1-M2 / A2`
  - 已在 `zservices/governance/adapters/data_operation_service_adapter.py` 落地；
  - 新增同层 `_execute_governed_operation(...)`；
  - 收口 `trigger_full_load_async / trigger_incremental_update_async / trigger_unified_download` 共有治理包装模板；
  - 保持入口函数名、trace 透传、metrics 更新时机、异常重抛语义不变。

#### 3.9.4 首轮切片后的最小验证建议

- 文档审查层：
  - 每个候选段都要能说清：
    - 输入来自哪里
    - 输出给谁
    - 失败时是抛异常还是返回字典
- 测试保护层：
  - adapter：
    - 至少保留 `tests/zservices/governance/test_data_operation_service_adapter.py` 的现有保护语义
  - orchestration：
    - 至少保留 `tests/integration/test_data_operation_service_unified.py` 对 unified download 返回结构的既有预期
- 零行为变化层：
  - 若未来真做同层整理，必须优先证明：
    - `trigger_unified_download` 的 dry-run / execute 主字段不变
    - adapter 对成功 / 失败的 metrics 更新时机不变
    - `get_operation_history` 的 best-effort 返回空列表语义不变
- 零行为变化验证机制：
  - 优先复用已有测试 fixture 或 fake service，不新造第二套样本体系。
  - 对 `trigger_unified_download`：
    - 至少保留一组 dry-run 样本和一组 execute 样本；
    - 采用字段级断言或 golden JSON 对比，输出 `V0 vs V1` 主字段 diff。
  - 对 adapter 指标更新：
    - 采用固定 fake service 成功/失败双样本，核对 `successful_operations / failed_operations / average_operation_time` 更新时机。
  - 对 `get_operation_history`：
    - 采用固定异常样本，证明非 `ValueError` 仍返回空列表。
- 当前轮推荐直接复用的保护点：
  - `tests/integration/test_data_operation_service_unified.py`
    - 保护 `trigger_unified_download` 的 dry-run / execute 主结构
  - `tests/zservices/governance/test_data_operation_service_adapter.py`
    - 保护 adapter 初始化与适配器口径
  - 若后续补新测试，优先做：
    - adapter fake service 的成功 / 失败 metrics 时机断言
    - `get_operation_history` 的非 `ValueError` 空列表语义断言

#### 3.9.5 进入下一阶段前置条件

- 只有同时满足以下条件，`P1` 才允许从“只读梳理”进入下一阶段：
  - `3.8.2` 的消费者表已用 `rg` 刷新；
  - `3.9.4` 的零行为变化验证机制已经落成可执行检查项；
  - 已确认本轮不会与 `fix-celue-1 / fix-jiaqiang-2` 正在推进的主线混轮；
  - 用户明确放行。

## 4. 专题 P2：统一下载核心职责过载

### 4.1 候选文件

- `zservices/data/core/unified_download_core.py`
- 首轮执行边界：
  - 只允许做职责切片草案、helper 候选归类、最小验证集设计
  - 允许在 `C6/C7/C8` 范围内做零行为同层 helper 收口
  - 不默认进入正式代码迁移

### 4.2 当前现象

- 单文件同时承担：
  - gap analysis 入口；
  - 单 symbol 下载；
  - 存储路径决策；
  - schema 归一；
  - symbol 文件增量合并；
  - 分数据类型特殊处理；
  - metadata 更新；
  - fallback / best-effort；
  - validation 与日志。
- 当前文件已经不仅是“下载核心”，更像“下载 + 存储 + 元数据 + 兼容补丁”的混合层。

### 4.3 真实风险

- 一处小改很容易误碰多个维度：
  - 下载语义；
  - 写盘语义；
  - metadata 语义；
  - 某个特殊数据类型兼容逻辑。
- `except Exception` 治理在这里会越来越接近“局部止血”，但不容易说明为什么某些异常该在这一层吞、某些不该。
- 后续如果再接入新数据类型，这个文件会继续膨胀。

### 4.4 为什么值得单独修

- 这是项目数据基础设施的关键承压点。
- 当前已经能看出：
  - 分类型规范化逻辑在长；
  - 保存前/保存后处理在长；
  - metadata 读取回补在长；
  - best-effort 与正式失败边界在长。
- 这类点如果不提前立专题，未来会变成“每次都只能局部补丁”的典型中心文件。

### 4.5 为什么不建议现在顺手改

- 它靠近正式下载主链、存储、metadata 更新。
- 当前任何拆法只要不够谨慎，都可能误伤：
  - 数据落盘；
  - 路径语义；
  - metadata；
  - 既有下载结果解释。
- 这已经超出“当前 except Exception 小批治理”的风险边界。

### 4.6 推荐的最小修订方向

- 保持文件仍为正式入口，不拆新主链。
- 只考虑做同层 helper 下沉，优先拆这几类纯局部职责：
  - symbol-based 合并策略；
  - 单数据类型 schema normalize；
  - metadata 回读与更新辅助；
  - 保存前后只读校验。
- 先做“职责切片草案 + 最小单测补位”，再考虑真正移动代码。
- 首轮“切片草案”最小产出物固定为：
  - 一张方法分组表；
  - 一张 helper 候选清单；
  - 一张现有测试 / 契约覆盖映射；
  - 一条最小验证集建议。
- 首轮明确禁止：
  - 不改正式入口函数名；
  - 不改存储路径语义；
  - 不改 metadata 字段和更新口径；
  - 不改下载 / 重试 / 落盘返回语义。

### 4.7 审核时必须先问的问题

- 哪些函数是正式入口，绝不能换调用方式？
- 哪些 per-data-type 特殊分支已经有稳定消费者依赖？
- 如果拆 helper，最小验证集是什么？
- 是否需要先补一轮只读 contract / py_compile / smoke test 再动结构？
- 若只做 helper 下沉，能否在固定样本输入下证明落盘路径、metadata 关键字段与主返回语义不变？

### 4.8 P2 只读职责切片草案

#### 4.8.1 职责分组表

- `C1 核心初始化与运行配置组`
  - 包含：
    - `_initialize_impl`
    - `_ensure_target_parent_writable`
    - `set_error_handling_mode`
    - `get_config_value`
  - 职责：
    - 核心依赖初始化
    - 写前守卫
    - fail-fast / tolerant 模式控制
- `C2 缺口分析入口组`
  - 包含：
    - `analyze_gaps`
    - `_get_symbols`
    - `_generate_trace_id`
  - 职责：
    - 获取 symbols
    - 调 GapAnalysisService
    - 转换为核心层标准返回
- `C3 下载入口编排组`
  - 包含：
    - `download_data`
    - `download_global_versioned`
    - `download_date_snapshot`
    - `download_period_snapshot`
  - 职责：
    - 提供不同存储模式/数据形态的下载入口
    - 负责成功/失败主返回语义
- `C4 snapshot / symbol store 转换组`
  - 包含：
    - `convert_date_snapshot_to_symbol_store`
    - `convert_date_snapshots_to_symbol_store`
    - `_derive_share_capital_snapshot_from_fundamental_snapshot`
  - 职责：
    - 既有 snapshot 转 symbol store
    - share_capital 派生兼容
- `C5 单 symbol 下载与落盘组`
  - 包含：
    - `_download_single_symbol`
    - `_save_data`
  - 职责：
    - 调 tushare handler
    - 处理 no-data / success / fail
    - 统一进入落盘与 metadata 更新
- `C6 schema normalize / merge 组`
  - 包含：
    - `_normalize_snapshot_df`
    - `_normalize_period_snapshot_df`
    - `_normalize_index_minute_30m_df`
    - `_merge_symbol_based_data`
    - `_load_saved_data_for_metadata`
  - 职责：
    - 各类 snapshot / period / symbol 数据规范化
    - 增量合并
    - metadata 回读辅助
- `C7 metadata 协调组`
  - 包含：
    - `_coerce_metadata_key`
    - `_coerce_metadata_date_range`
    - `_update_metadata_no_data`
    - `_update_metadata_with_data`
  - 职责：
    - metadata key / 日期范围统一
    - 无数据 / 有数据元数据写入
- `C8 路径与命名组`
  - 包含：
    - `_get_snapshot_rel_path`
    - `_get_period_rel_path`
    - `_get_global_versioned_rel_path`
    - `_get_date_based_file_name`
    - `_get_subdir`
    - `_get_file_suffix`
    - `_normalize_yyyymmdd`
    - `_list_snapshot_trade_dates`
    - `_get_dual_storage_spec`
  - 职责：
    - 路径、命名、日期、双存储布局辅助
- `C9 验证组`
  - 包含：
    - `validate_data`
  - 职责：
    - 目录级校验结果转核心层 ValidationReport

#### 4.8.2 helper 候选清单

- 第一优先 helper 候选：
  - `metadata 协调组（C7）`
    - 原因：
      - 纯辅助性质强；
      - 规则集中；
      - 相对容易单测保护。
  - `schema normalize / merge 组（C6）`
    - 原因：
      - 已经天然像工具函数集合；
      - 现有测试覆盖也较多；
      - 最适合继续同层抽离为局部 helper。
  - `路径与命名组（C8）`
    - 原因：
      - 纯规则映射；
      - 对正式入口影响最间接；
      - 适合先做结构收口。
- 第二优先 helper 候选：
  - `C5` 中 `_save_data` 内部的“按 storage_mode 决策路径 + merge 写入”段
    - 原因：
      - 逻辑密集；
      - 但仍贴近正式落盘语义，优先级低于 `C6/C7/C8`。
- 当前不建议优先抽离的组：
  - `C3 下载入口编排组`
  - `C4 snapshot / symbol store 转换组`
  - 原因：
    - 离正式入口太近；
    - 返回语义和调用语义敏感；
    - 首轮不适合作为结构整理切入点。
- 同文件 helper 名称草案：
  - `C7`：
    - `_coerce_metadata_identity`
    - `_write_metadata_result`
  - `C6`：
    - `_normalize_snapshot_like_df`
    - `_merge_symbol_store_rows`
  - `C8`：
    - `_resolve_storage_paths`
    - `_resolve_storage_naming`
  - 说明：
    - 当前只是命名草案，目的是提前避撞与收敛语义，不代表现在就拆文件。

#### 4.8.3 现有测试 / 契约覆盖映射

- 路径 / 日期 / 命名相关
  - `tests/unit/test_unified_download_core_macro_path.py`
  - `tests/unit/test_unified_download_core_ths_sector_paths.py`
  - `tests/unit/test_unified_download_core_period_snapshot_fina_indicator.py`
- symbol-based 排序 / 合并 / 规范化相关
  - `tests/zservices/data/test_unified_download_core_symbol_based_stock_daily_sort.py`
  - `tests/zservices/data/test_unified_download_core_dual_storage_date_normalization.py`
- `INDEX_MINUTE_30M` 相关
  - `tests/zservices/data/test_unified_download_core_index_minute_30m.py`
- metadata / 合约相关
  - `tests/unit/zservices/data/test_metadata_ssot_backfill_contracts.py`
  - `tests/unit/zservices/data/test_d_stage_registered_data_types_contracts.py`
- 写保护 / 可写性守卫相关
  - `tests/unit/test_unified_download_core_write_guard.py`
- 空快照 / 兼容 no-data 相关
  - `tests/unit/test_unified_download_core_empty_event_snapshot.py`
- 文档契约 / 正式入口相关
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/howto/add_new_data_type_checklist.md`

#### 4.8.4 最小验证集建议

- 若未来只整理 `C6/C7/C8`：
  - Docker/app：
    - `python -m py_compile zservices/data/core/unified_download_core.py`
    - `git diff --check -- zservices/data/core/unified_download_core.py`
  - 最小测试集建议：
    - `tests/zservices/data/test_unified_download_core_symbol_based_stock_daily_sort.py`
    - `tests/zservices/data/test_unified_download_core_dual_storage_date_normalization.py`
    - `tests/zservices/data/test_unified_download_core_index_minute_30m.py`
    - `tests/unit/zservices/data/test_metadata_ssot_backfill_contracts.py`
    - `tests/unit/test_unified_download_core_write_guard.py`
- 若未来触到 `C3/C4/C5`：
  - 需要额外补：
    - 与 `download_date_snapshot`
    - `download_global_versioned`
    - `convert_date_snapshots_to_symbol_store`
    - no-data / empty snapshot 语义
    直接相关的测试保护。
- 放行条件：
  - 上述最小测试集必须全绿，才允许进入下一轮 helper 下沉。
  - 任一 fixture 的主输出与基线 diff 非零，默认整批回退该次同层整理。

#### 4.8.4A P2 已实施记录（2026-05-28）

- `P2-M1`
  - 已在 `zservices/data/core/unified_download_core.py` 落地第一步最小收口；
  - 新增 `_build_metadata_update_payload(...)`；
  - 把 `_update_metadata_with_data(...)` 中“文件大小计算 + metadata 范围与额外字段组装”收为同层 helper；
  - metadata 的 key / start / end / record_count / extra 字段组装语义保持不变。
- `P2-M2`
  - 已在同文件落地第二步最小收口；
  - 新增 `_persist_metadata_update(...)`；
  - 把 `_update_metadata_no_data(...)` 与 `_update_metadata_with_data(...)` 的最终 metadata 持久化收为同层 helper；
  - `downloaded=True/False`、`note` 字段、metadata save 时机与落盘语义保持不变。
- `P2-M3`
  - 已在同文件落地第三步最小收口；
  - 新增 `_resolve_metadata_identity(...)`；
  - 把 no-data / with-data 两条分支中重复的 metadata `key + start/end` 解析收为同层 helper；
  - `storage_mode` 判定、global_versioned version key、date-based start/end 归一化语义保持不变。
- `P2-M4`
  - 已在同文件落地第四步最小收口；
  - 新增 `_get_snapshot_path_spec(...)` 与 `_get_snapshot_scan_spec(...)`；
  - 把 `_get_snapshot_rel_path(...)`、`_get_dual_storage_spec(...)`、`_list_snapshot_trade_dates(...)` 共享的 snapshot 路径/文件名事实收为同层 helper；
  - 所有既有 snapshot 相对路径、dual-storage snapshot 读取路径、按文件名扫描交易日的规则保持不变。
- 当前明确保持不变：
  - 正式入口函数名；
  - 落盘路径；
  - metadata key / start / end / downloaded / extra 字段语义；
  - `INDEX_MINUTE_30M` 的特殊 metadata 摘要逻辑。

#### 4.8.5 首轮零行为边界

- 首轮只读治理或 helper 下沉必须保持：
  - 正式入口函数名不变；
  - README / PROJECT_CONTRACTS 认可的 core 入口事实不变；
  - 落盘路径语义不变；
  - metadata key / start / end / downloaded 关键语义不变；
  - `DownloadResult` / `GapAnalysisResult` / `ValidationReport` 主返回语义不变。
- 零行为变化验证机制：
  - 优先使用现有测试样本和现有契约读法，不新造第二套下载主链样本。
  - 对 `C6/C7/C8`：
    - 采用字段级断言或 golden 输出对比；
    - 至少比较：
      - 落盘相对路径
      - metadata key / start / end / downloaded
      - `INDEX_MINUTE_30M` 规范化后的关键列
  - 对 `convert_date_snapshots_to_symbol_store`：
    - 至少保留固定日期范围样本，输出 `V0 vs V1` 的转换结果 diff。

#### 4.8.6 进入下一阶段前置条件

- 只有同时满足以下条件，`P2` 才允许从“职责切片草案”进入下一阶段：
  - `4.8.3` 的测试 / 契约覆盖映射已补齐到足够保护目标组；
  - `4.8.4 / 4.8.5` 的最小验证集与零行为机制已可执行；
  - 已确认不会误碰 README / `PROJECT_CONTRACTS.md` 认可的 core 入口事实；
  - 用户明确放行。

## 5. 专题 P3：策略 lane 选股函数职责混杂

### 5.1 候选文件

- `strategies/stock_selector_modules/stock_selector_trader_lane_selectors.py`
- 可联动观察：
  - `strategies/stock_selector.py`
  - `fix-celue-1.md`
- 当前执行边界：
  - 只作为观察专题记录
  - 不默认进入下一轮执行

### 5.2 当前现象

- 单个 lane 函数内部同时混有：
  - trader 风格规则；
  - 候选池筛选；
  - 基本面打分；
  - 技术指标辅助；
  - fallback 产出；
  - diagnostics 留痕；
  - best-effort defensive。
- 例如 `stable / trend / opportunistic` 各自函数里，既在做业务规则，也在做大量容错与解释层处理。

### 5.3 真实风险

- 业务公式与 defensive fallback 混在一起后，很难判断：
  - 哪部分是正式行为；
  - 哪部分只是为了“不报错、先产出”；
  - 哪部分 diagnostics 只是描述，不该参与决策。
- 继续治理这里时，容易把“真实选股语义”与“只读补救逻辑”一起动到。

### 5.4 为什么值得单独修

- 这是正式策略边界附近最典型的“长函数 + 多责任”点之一。
- 如果未来要继续做：
  - 选股修题；
  - diagnostics 收口；
  - fallback 语义核对；
  - 异常收窄；
  这里迟早要单独治理。

### 5.5 为什么不建议现在优先执行

- 它更接近正式选股行为，不适合在“顺手整理”中推进。
- 当前任何“拆函数”如果没有配套证据，都可能变成行为改动。
- 它还受 `fix-celue-1` 当前总顺序与 `fix-jiaqiang-2` lane 开工条件约束：
  - 当前 selector / reward 主线仍在演进；
  - 未经总入口明确放行，不应把 lane 容器整理和正式选股修题混成同一轮。
- 因此它适合作为观察项和后续专题，不适合作为当前第一优先执行项。

### 5.6 推荐的最小修订方向

- 先不动打分公式，不动正式筛选阈值。
- 先做语义切片：
  - 业务评分段；
  - fallback 产出段；
  - diagnostics 留痕段；
  - best-effort defensive 段。
- 只有在“段落边界”先说清后，才讨论是否抽 helper 或统一异常边界。
- 若未来进入执行，必须进一步收窄为：
  - 一次只处理一个 lane；
  - 先做语义切片，不默认抽 helper；
  - 先确认 formal current、fallback 依赖和 diagnostics 消费者，再决定能不能改。

### 5.6.1 P3 实施前置卡：零行为证明卡

- 当前结论：
  - `P3` 只有在“结构整理能被证明为零行为”时，才允许进入实施；
  - 在此之前，`P3` 只允许做只读调研、语义切片、fixture 设计、消费者盘点，不允许直接做 helper 抽取或函数重排。
- 当前已确认的代码事实：
  - 正式入口仍是 `strategies/stock_selector.py::select_stocks(...)`；
  - `stable / trend / opportunistic / explorer` 4 个 lane 已经下沉到 `strategies/stock_selector_modules/stock_selector_trader_lane_selectors.py`；
  - 当前测试对 lane 主行为的直接保护仍偏薄，已看到的命中主要是：
    - `tests/strategies/test_stock_selector_lgbm_ranker.py`
    - `tests/unit/strategies/test_stock_selector_selection_scoring.py`
  - 现阶段还不能仅凭“代码更整洁”推定行为不变。
- 固定放行条件：
  - 一次只允许处理 `1` 个 lane；
  - 必须先有固定输入 fixture：
    - 固定候选池；
    - 固定 `market_env`；
    - 固定 snapshot / 本地特征 / 基本面返回；
    - 固定 fallback 触发条件；
  - 必须先有零行为断言，至少覆盖：
    - `selected_symbols` 不变；
    - `score_list` 或等价排序结果不变；
    - `_pending_diagnostics` 关键字段不变；
    - `_pending_used_supervised` 不变；
    - fallback 触发与 drop reason 统计不变。
- 未满足前禁止事项：
  - 禁止一次改多个 lane；
  - 禁止先抽 helper 再补测试；
  - 禁止把 diagnostics 字段改名或改层级；
  - 禁止顺手收窄正式评分/筛选语义；
  - 禁止把 fallback defensive 重排和 `fix-celue-1` 正式修题混成同一轮。
- 推荐的首张实施前置卡：
  - `P3-G0 stable lane 零行为证明卡`
  - 只做：
    - `stable` lane 语义切片；
    - formal current / fallback / diagnostics 消费者盘点；
    - 固定 fixture 与零行为断言测试设计；
  - 不做：
    - lane 主体重排；
    - helper 抽取；
    - 阈值或评分规则调整。
- `P3-G0 stable lane` 当前只读结论：
  - 入口链路：
    - `strategies/stock_selector.py::select_stocks(...)`
    - `strategies/stock_selector.py::_select_stable_stocks(...)`
    - `strategies/stock_selector_modules/stock_selector_trader_lane_selectors.py::_select_stable_stocks(...)`
  - 当前稳定输出面：
    - 返回 `selected_stocks`
    - `_pending_scores`
    - `_pending_diagnostics`
    - `_pending_used_supervised=False`
  - 当前 `stable` lane 内至少混有：
    - offline/comprehensive 模式分流；
    - 基本面过滤；
    - local snapshot feature 读取；
    - 稳健评分补分；
    - diagnostics 组装；
    - best-effort 异常兜底。
  - 当前主行为测试保护偏薄：
    - 已看到 `select_stocks(..., trader_type=\"stable\")` 的命中；
    - 现已补上 `stable lane` 首批固定 fixture 零行为锁定：
      - comprehensive 模式；
      - daily_basic/offline 模式；
      - best-effort 异常坏样本跳过。
  - 推荐先补的零行为断言：
    - comprehensive 模式下：选股清单、TopN 顺序、`selection_kind=stable`、`fundamental_data_mode=comprehensive` 不变；
    - daily_basic/offline 模式下：选股清单、TopN 顺序、`fundamental_data_mode=daily_basic` 不变；
    - best-effort 异常样本下：坏样本被跳过、其余候选顺序不变；
    - 空股票池下：返回空列表语义不变。
  - 当前已确认的 diagnostics 消费面：
    - `select_stocks(...)` 会把 `_pending_diagnostics` 写入：
      - `selection_history`
      - `get_last_selection_payload()`
    - 因此 `stable lane` diagnostics 不是纯内部细节，不能在结构整理时顺手改名、改层级或改关键字段语义。
- `P3-G0 stable lane` 完成前，不得宣称：
  - `P3` 已具备实施条件；
  - `stable lane` 可以安全重排；
  - 现有测试已经足以覆盖结构整理零行为。
- `P3-G0 stable lane` 完成判定：
  - 已完成只读语义切片；
  - 已完成首批固定 fixture 零行为测试；
  - 已确认 diagnostics 至少会进入 `selection_history / get_last_selection_payload()`；
  - 但这仍不等于 `P3` 已可实施，只代表：
    - `stable lane` 已具备进入“是否允许首张真正实施卡”的评估前提。
- 只有在以下条件同时满足后，才允许进入 `P3` 真正实施卡：
  - `P3-G0` 已完成；
  - 固定 fixture 下可证明零行为；
  - 用户明确放行；
  - 与当期 `fix-celue-1` 主线无冲突。

### 5.6.2 P3-G0 trend lane 零行为证明卡

- 当前结论：
  - `trend lane` 存在与 `stable lane` 类似的可控切口；
  - 但在进入第一张真实实施卡前，仍需先补 `G0`，避免直接碰技术确认语义。
- 当前已确认的代码事实：
  - 入口链路：
    - `strategies/stock_selector.py::select_stocks(...)`
    - `strategies/stock_selector.py::_select_trend_stocks(...)`
    - `strategies/stock_selector_modules/stock_selector_trader_lane_selectors.py::_select_trend_stocks(...)`
  - 当前稳定输出面：
    - 返回 `selected_stocks`
    - `_pending_scores`
    - `_pending_diagnostics`
    - `_pending_used_supervised=False`
  - 当前 `trend lane` 内至少混有：
    - offline/comprehensive 模式分流；
    - 基本面过滤；
    - growth_score 门槛；
    - 技术确认（`rsi / macd_signal / ma_trend`）；
    - `peg / peg_rating` 与 `return_20d` 加成；
    - row 组装；
    - best-effort 异常兜底。
- 固定放行条件：
  - 一次只允许处理 `trend` 这一个 lane；
  - 必须先有固定输入 fixture：
    - 固定候选池；
    - 固定 `market_env`；
    - 固定基本面返回；
    - 固定技术指标返回；
    - 固定本地 `return_20d` 读取结果；
  - 必须先有零行为断言，至少覆盖：
    - comprehensive 模式下的选股清单、TopN 顺序、`selection_kind=trend`、`fundamental_data_mode=comprehensive`；
    - daily_basic/offline 模式下的选股清单、TopN 顺序、`fundamental_data_mode=daily_basic`；
    - 技术确认不通过时的过滤语义；
    - 技术指标异常时的跳过语义。
- 当前已确认的 diagnostics 消费面：
  - 与 `stable lane` 相同，`select_stocks(...)` 会把 `_pending_diagnostics` 写入：
    - `selection_history`
    - `get_last_selection_payload()`
  - 因此 `trend lane` diagnostics 同样不能顺手改名、改层级或改关键字段语义。
- 完成前禁止事项：
  - 禁止直接重排技术确认逻辑；
  - 禁止先抽 helper 再补测试；
  - 禁止顺手改 growth / RSI / MACD / MA 趋势门槛；
  - 禁止把 `return_20d` 读取与正式筛选语义一起改。
- 推荐的首张真实实施卡候选：
  - `trend` bonus + row 组装局部收口卡；
  - 或更小一档的 `return_20d` 本地加成读取局部收口卡。

### 5.6.3 P3-G0 opportunistic / explorer lane 模板化零行为证明卡

- 通用结论：
  - `opportunistic / explorer` 仍需保留各自 `G0`；
  - 但可复用 `stable / trend` 已形成的 G0 骨架，不再重复写大段通用内容；
  - 各自只补差异风险、fixture 覆盖和禁止事项。
- 共同固定项：
  - 入口链路仍是：
    - `strategies/stock_selector.py::select_stocks(...)`
    - `strategies/stock_selector.py::_select_<lane>_stocks(...)`
    - `strategies/stock_selector_modules/stock_selector_trader_lane_selectors.py::_select_<lane>_stocks(...)`
  - 稳定输出面仍是：
    - 返回 `selected_stocks`
    - `_pending_scores`
    - `_pending_diagnostics`
    - `_pending_used_supervised=False`
  - diagnostics 消费面仍是：
    - `selection_history`
    - `get_last_selection_payload()`
- `opportunistic` 差异风险：
  - 当前主要混有：
    - offline/comprehensive 模式分流；
    - 基本面过滤；
    - `peg / peg_rating / ev_ebitda_rating` 低估奖励；
    - row 组装；
    - best-effort 异常兜底。
  - 固定 fixture 至少应覆盖：
    - 低估奖励排序；
    - daily_basic/offline 模式 diagnostics；
    - 单个坏样本跳过。
  - 禁止事项：
    - 禁止顺手改 `peg_rating == undervalued` 语义；
    - 禁止顺手改 `ev_ebitda_rating == undervalued` 语义；
    - 禁止把低估奖励改成爆发/右侧确认规则；
    - 禁止改 `_pending_diagnostics` 结构。
- `explorer` 差异风险：
  - 当前主要混有：
    - 候选池获取；
    - 基本面预筛；
    - 基本面全缺时 fallback volume rank；
    - 结构修复轻量技术加减分；
    - drop_reasons 诊断；
    - best-effort defensive。
  - 当前已有较厚测试覆盖：
    - `tests/unit/strategies/test_stock_selector_explorer.py`
    - 覆盖非空产出、fallback volume rank、默认 TopN、过热追涨惩罚。
  - 后续若进入真实实施卡，必须先判断是否需要补更直接的 `select_stocks(..., trader_type="explorer")` 固定 fixture；
  - 禁止事项：
    - 禁止先动 fallback 触发语义；
    - 禁止改 `drop_reasons` 关键字段；
    - 禁止把结构修复读法改成追涨规则；
    - 禁止跨 lane 抽通用技术评分 helper。

#### 5.6.3A P3 传统 lane 零行为 helper 收口实施记录（2026-05-28）

- 当前状态：
  - 已实施；
  - 已验证；
  - 属于零行为同层 helper 收口。
- 修改文件：
  - `strategies/stock_selector_modules/stock_selector_trader_lane_selectors.py`
- 已实施小卡 1：
  - 新增 `_build_lane_pending_diagnostics(...)`
  - 收口 `stable / trend / opportunistic` 三条 lane 的重复 diagnostics 组装。
- 已实施小卡 2：
  - 新增 `_finalize_traditional_lane_selection(...)`
  - 收口三条 lane 共有的：
    - 排序；
    - `selected_stocks` 提取；
    - `_pending_scores` 设置；
    - `_pending_diagnostics` 设置；
    - `_pending_used_supervised=False` 收尾。
- 已实施小卡 3：
  - 新增 `_normalize_local_market_features(...)`
  - 收口 `stable / trend` 共用的本地特征表规范化：
    - 空表透传；
    - `symbol` 转字符串；
    - 统一按 `symbol` 建索引。
- 已实施小卡 4：
  - 新增 `_resolve_lane_data_mode(...)`
  - 收口 `stable / trend / opportunistic` 共有的 `analysis.data_mode` 解析与 `offline_mode` 回退逻辑。
- 已实施小卡 5：
  - 新增 `_build_stable_lane_score_row(...)`
  - 收口 `stable` 内部：
    - `daily_basic` 分支的 `feat_row` 提取；
    - `daily_basic / comprehensive` 双分支 score_row 决策。
- 已实施小卡 6：
  - 新增 `_build_trend_lane_score_row(...)`
  - 收口 `trend` 内部：
    - growth 门槛判断；
    - 技术确认读取与跳过语义；
    - `trend` score_row 组装调用。
- 明确保持不变：
  - `stable / trend / opportunistic` 的筛选条件；
  - 打分公式；
  - 排序结果；
  - diagnostics 字段名与取值；
  - 异常路径与空结果语义。
- Docker/app 验证保护：
  - `tests/unit/strategies/test_stock_selector_stable_lane_zero_behavior.py`
  - `tests/unit/strategies/test_stock_selector_trend_lane_zero_behavior.py`
  - `tests/unit/strategies/test_stock_selector_opportunistic_lane_zero_behavior.py`
- 当前收益：
  - 传统三条 lane 的收尾逻辑更统一；
  - 后续继续做零行为整理时，有现成 helper 可复用；
  - 降低不同 lane 后续局部修改后悄悄漂移的风险。

### 5.6.4 P3-explorer 去 fallback 化设计与实施记录

- 当前结论：
  - `fallback_volume_rank` 已退役；
  - 当前不再用成交量硬凑 `explorer` 候选；
  - 无基本面通过、且无轻技术修复态候选时，`explorer` 返回显式空结果。
- 当前已确认的代码事实：
  - 原 `fallback_volume_rank` 只在以下条件触发：
    - `candidate_stocks` 不为空；
    - 但 `_fundamental_filter(...)` 之后 `pre_candidates` 为空。
  - A1 修复后，`analysis is None` 的候选会先尝试轻技术修复态软入围。
  - 若软入围仍失败，当前行为为：
    - `selected_symbols=[]`
    - `scores=[]`
    - `diagnostics.selection_kind=no_structural_repair_candidate`
  - 当前实现位置：
    - `strategies/stock_selector_modules/stock_selector_trader_lane_selectors.py::_select_explorer_stocks(...)`
  - 当前测试已锁定无修复态时返回空：
    - `tests/unit/strategies/test_stock_selector_explorer.py::test_explorer_returns_empty_when_fundamental_missing_and_no_repair_signal`
  - 当前项目对 `empty_candidate_pool` 有显式防御读法：
    - `zservices/preflight/rl_step_c_system_review_service.py`
    - `tests/unit/test_cloud_review_payload_service.py`
  - 人话：
    - `explorer` 没有修复证据时宁可空席位，不再用成交量把候选硬凑出来。

#### 5.6.4.1 为什么最终允许退役

- 退役前已完成代码层分析：
  - `fallback_volume_rank` 的剩余触发条件只剩“候选存在，但没有基本面通过，也没有任何轻技术修复态候选”；
  - 该场景继续按成交量选股，会把 `explorer` 从“结构修复”退化成“流动性排序”；
  - 空 `selected_symbols` 在下游 UI / 报告 / 计划生成测试中已有合法读法，不是硬崩契约。
- 因此最终选择：
  - 不再保留成交量兜底；
  - 用 `no_structural_repair_candidate` 显式表达“当天没有 explorer 修复候选”；
  - 保留 `empty_candidate_pool` 继续表达“候选池自身为空”。

#### 5.6.4.2 推荐目标

- 目标不是“保住 fallback”；
- 目标是：
  - 让 `explorer` 正常主路径更少出现 `pre_candidates == []`；
  - 无修复态时显式返回空；
  - 避免成交量排序冒充 explorer 能力。

#### 5.6.4.3 推荐方案 A（首选）

- 名称：
  - `explorer` 前置硬过滤软化卡
- 设计思路：
  - 不先删 `fallback_volume_rank`；
  - 先把 `_fundamental_filter(...)` 在 `explorer` 上的“全有或全无”硬筛，改成更保守的弱过滤 / 降权进入；
  - 让更多“修复中但基本面不够漂亮”的票先进入 `pre_candidates`，再交给后面的轻技术修正。
- 允许的最小变化方向：
  - 将部分 `analysis is None` 的分支，改为“带惩罚分的低优先级入围”而不是直接丢弃；
  - 或在 `explorer` lane 内新增只读局部评分构造，把“基本面不足”表达为扣分，而不是表达为硬剔除。
- 预期收益：
  - 主路径仍保持“结构修复 + 轻技术确认”语义；
  - fallback 触发率自然下降；
  - 退役 fallback 时更可控。
- 当前风险：
  - 这已经是正式选股语义变化；
  - 必须单独开中风险卡；
  - 必须补更直接的固定 fixture 和至少一轮 Docker/app 相关 pytest。

#### 5.6.4.4 备选方案 B（次选）

- 名称：
  - `fallback_volume_rank` 触发条件收窄卡
- 设计思路：
  - 保留 fallback 机制；
  - 但只允许在“数据缺失 / 读取异常 / 非数值污染”时触发；
  - 对“纯 fundamental_filtered 全空”不再 fallback。
- 优点：
  - 直接约束“因为筛太严而退化成 volume 排序”的场景。
- 缺点：
  - 一样会制造 `explorer` 空席位；
  - 行为变化更硬；
  - 很可能需要同步修改 UI/评审读法与相关测试。
- 当前判断：
  - 比直接删除稍稳；
  - 但仍不属于当前低风险治理范围。

#### 5.6.4.5 当前不推荐方案

- 不推荐：
  - 直接删除 `fallback_volume_rank` 分支；
  - 不加替代路径就让 `pre_candidates == []` 直接空返回；
  - 用“空结果更真实”作为唯一理由推进。
- 原因：
  - 这会把“能力语义问题”硬改成“非空契约断流问题”；
  - 不能证明整体风险更低。

#### 5.6.4.6 允许重启实施的条件

- 只有同时满足以下条件，才允许重启 `explorer` 去 fallback 化实施卡：
  - 已明确采用方案 A 或方案 B，而不是“先删再看”；
  - 已补 explorer 固定 fixture，覆盖：
    - 基本面全空；
    - 基本面部分可用；
    - 技术加减分影响排序；
    - 非空契约是否改变；
  - 已明确谁生产、谁消费 `explorer` 空结果或非空结果；
  - 已明确这次改动属于正式选股语义变更，不再包装成零行为整理；
  - 用户再次明确放行。

#### 5.6.4.7 当前推荐读法

- 当前 `fallback_volume_rank` 的正确读法不是：
  - “这就是 explorer 的正式能力”；
- 当前正确读法应是：
  - “这是 explorer 主路径落空后的保底工程兜底，短期保留，长期争取退出”。

#### 5.6.4.8 方案 A 实施前置卡（已完成）

- 当前状态：
  - 用户已选定方案 A；
  - 方案 A 已收窄成 `P3-explorer-A1 基本面硬过滤软化最小卡`；
  - A1 已完成最小实现和固定 fixture 验证；
  - 后续经代码层分析确认剩余 fallback 与 explorer 语义冲突，已完成退役。
- 本卡目标：
  - 把 `explorer` 的“前置硬过滤软化”收敛成最小改点；
  - 明确 fixture、消费者、停止条件；
  - 只有这些前置项都清楚后，才允许进入第一张实现卡。

##### 5.6.4.8.1 最小改点候选

- 推荐唯一首改点：
  - `strategies/stock_selector_modules/stock_selector_trader_lane_selectors.py::_select_explorer_stocks(...)`
- 只允许改这一段中的 `base_scored / pre_candidates` 形成逻辑：
  - `analysis is None` 当前直接计入 `fundamental_filtered` 并 `continue`
  - 方案 A 候选方向：
    - 将其中一部分改为“保底低分入围”
    - 或“带惩罚分入围”
- 当前不允许改的段：
  - `candidate_stocks = self._get_candidate_stocks(...)`
  - `fallback_volume_rank` 分支本身
  - 轻技术加减分规则
  - `drop_reasons` 字段名
  - `top_n / candidate_limit` 配置语义

##### 5.6.4.8.2 推荐第一张实现卡的边界

- 名称建议：
  - `P3-explorer-A1 基本面硬过滤软化最小卡`
- 只允许做：
  - 新增一个 explorer 局部 helper，专门决定：
    - `analysis is None` 时是否允许低分入围；
    - 若允许，保底分数如何表达。
  - 在固定 fixture 下证明：
    - 原本走 fallback 的样本，能改走主路径；
    - 非 fallback 样本排序不被意外打穿。
- 不允许做：
  - 删除 fallback 分支；
  - 修改技术惩罚阈值；
  - 改 UI 读法；
  - 改跨 lane 共用 helper；
  - 把 `explorer` 改成与 `stable / trend / opportunistic` 同构。

##### 5.6.4.8.3 固定 fixture 最少覆盖

- `F1 基本面全空样本`
  - 当前会走 `fallback_volume_rank`
  - 方案 A 后应验证：
    - 是否能由主路径低分入围接住；
    - 若不能接住，也必须保留 fallback 语义不变。
- `F2 基本面部分可用样本`
  - 既有正常候选 + 若干 `analysis is None`
  - 验证低分入围是否只影响尾部，不打穿头部正常排序。
- `F3 技术惩罚样本`
  - 同分或近分条件下，过热追涨票仍应被压后；
  - 防止方案 A 把“弱基本面补入围”误改成“右侧追高优先”。
- `F4 非空契约样本`
  - 验证 `selected_symbols / scores / diagnostics.selection_kind` 的读法是否仍稳定。

##### 5.6.4.8.4 消费者确认最小清单

- 实施前至少确认以下消费者只依赖：
  - `selected_symbols`
  - `scores`
  - `diagnostics.selection_kind`
  - `selection_count`
- 当前最小必看入口：
  - `zservices/jobs/data_update_scheduler/scheduler_stock_selection.py`
  - `zui/pages/trading_plan_page.py`
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py`
- 若发现有消费者假设：
  - `explorer` 永远非空；
  - 或假设 fallback / 主路径字段名固定；
  - 必须先记录，再决定是否允许实施。

##### 5.6.4.8.5 停止条件

- 出现以下任一情况，方案 A 当前轮停止，不进入实现：
  - 说不清“低分入围”的最低语义边界；
  - 说不清 fixture 下什么算可接受行为变化；
  - 发现会波及正式交易计划生成的关键排序消费者；
  - 需要同时改技术惩罚阈值才能让方案 A 成立；
  - 需要同步改多个 lane 才能自洽。

##### 5.6.4.8.6 本卡完成判定

- 只有同时满足以下条件，才算方案 A 前置卡完成：
  - 已明确唯一首改点；
  - 已明确首张实现卡边界；
  - 已列出固定 fixture；
  - 已列出最小消费者确认清单；
  - 已列出停止条件。
- 完成后状态：
  - 方案 A 已从“方向”收敛到“可审核的小实现卡”；
  - A1 已按本卡边界落地；
  - `fallback_volume_rank` 已退役为 `no_structural_repair_candidate` 显式空结果。

#### 5.6.4.9 P3-explorer-A1 基本面硬过滤软化最小卡实施记录

- 当前状态：
  - 已实施；
  - 已验证；
  - 已退役 `fallback_volume_rank`。
- 修改文件：
  - `strategies/stock_selector_modules/stock_selector_trader_lane_selectors.py`
  - `tests/unit/strategies/test_stock_selector_explorer.py`
- 实施内容：
  - 新增 explorer 局部 helper：
    - `_build_explorer_soft_fundamental_entry(...)`
  - 当 `_fundamental_filter(...)` 对全部候选返回 `None`，且 `base_scored` 为空时：
    - 不直接进入 `fallback_volume_rank`；
    - 先尝试把满足轻技术修复态的候选低分纳入主路径；
    - 若软入围失败，返回显式空结果 `no_structural_repair_candidate`。
- 软入围条件：
  - `ma_trend == "up"`
  - `macd_signal > 0`
  - `35 <= rsi < 78`
  - 本地行情 `volume > 0`
- 明确不做：
  - 不修改轻技术惩罚阈值；
  - 不修改 `drop_reasons` 字段名；
  - 不修改 `top_n / candidate_limit` 配置语义；
  - 不改 UI 读法；
  - 不改跨 lane 共用 helper。
- 行为变化边界：
  - 这是正式选股语义变化，不是零行为整理；
  - 只影响 `explorer` 在“基本面全缺 / 全被过滤且存在轻技术修复态候选”时的路径选择；
  - 原本直接 `fallback_volume_rank` 的部分样本，现在可先走 `structural_repair_fundamental_then_light_technical`；
  - 如果不存在满足软入围条件的候选，现在返回 `selected_symbols=[]`，并写 `selection_kind=no_structural_repair_candidate`。
- 固定 fixture 覆盖：
  - `test_explorer_returns_empty_when_fundamental_missing_and_no_repair_signal`
    - 锁定弱技术形态不再走成交量兜底，而是显式空结果。
  - `test_explorer_soft_fundamental_entry_prefers_repair_like_symbols_before_fallback`
    - 锁定基本面全空但存在技术修复态时，先走主路径而不是成交量 fallback。
- 当前收益：
  - 降低 `explorer` 在基本面缺失场景下退化成纯成交量排序的概率；
  - 完全移除成交量兜底，避免能力倒退；
  - 用显式空结果暴露“当天没有修复候选”，便于 UI / review / replay 正确诊断。
- 风险残留：
  - A1 会改变特定样本的 `explorer` 选股结果；
  - 当前只用固定 fixture 验证局部语义，尚未做历史窗口 replay；
  - 空席位会减少特定场景下 explorer 候选覆盖率，但比成交量硬凑更符合 explorer 职责。

### 5.7 审核时必须先问的问题

- 哪些 lane 当前已经是 formal current？
- 哪些 fallback 只是为了不空仓，哪些已经被当正式行为依赖？
- diagnostics 字段里哪些有 UI / 报告 / review 消费者？
- 如果只重排函数结构，如何证明行为零变化？
- 在固定输入 fixture、固定 `market_env`、固定候选池样本下，能否证明对应 lane 的选股清单与关键 diagnostics 不变？

## 6. 当前不建议立刻立项的方向

- `trader_*` 更深层行为主链：
  - 太接近正式交易裁决，当前不适合作为“历史包袱清理”起手点。
- reward / training / MarketEnv active model：
  - 语义敏感，且不属于本轮“职责混杂治理”的最小闭环。
- scheduler 主循环和主下载重试循环：
  - 影响面过大，不适合先拿来做治理试点。
- 上述“不建议立刻立项”只针对 `zhili-3` 当前轮次，不表示这些区域永久不动。

## 7. 推荐执行顺序

- 第一步：
  - 先完成 `P1` 的同层 helper 收口与保护测试。
- 第二步：
  - 再完成 `P2` 的 metadata / normalize / 路径辅助小步收口。
- 第三步：
  - `P3` 只在具备零行为证明或正式专项授权时继续推进。
- 第四步：
  - 若 `P3` 启动，优先从零行为护栏和只读切片开始，不直接改选股主语义。
- 以上顺序不建议调换；除非后续出现新的正式证据，证明 `P2` 或 `P3` 比 `P1` 更急迫且边界更可控。

## 8. 建议的后续使用方式

- 本文档适合作为“多轮审核前的候选池”。
- 后续每轮只做两件事之一：
  - 补证据，删掉不值得立项的点；
  - 把一个专题收窄成可执行的最小治理任务卡。
- 不建议把本文档继续扩成“大而全历史问题大全”。
- 默认目标不是“记录所有问题”，而是筛出少数真正值得动手的点。

## 9. 旧 daily_basic fallback 分阶段退役结论（2026-05-27，北京时间）

- 当前结论：
  - `StockSelector` 的旧 `daily_basic` 基本面筛选与传统 lane，当前不再是正式优先主链。
  - 正式 selector 优先路径已经切到：
    - `lgbm_ranker_enabled=true`
    - `selector_score_return_blend_v1`
  - 因此，旧 `daily_basic` 基本面硬门槛应按 `legacy/fallback-only` 理解，不应继续被解释为正式 selector admission gate。
  - 但当前仍不能直接物理删除：
    - `StockSelector` 在 LGBM 不可用时仍会回退到传统 lane；
    - `team_gate_long_window_compare_service`、若干 tools、单测仍复用这条 fallback；
    - `tests/unit/strategies/test_stock_selector_fundamental_filter_contract.py` 仍显式保护本地 daily_basic 契约。

### 9.1 第 1 步：确认 formal current / fallback / diagnostics 边界

- 已完成。
- 当前正式读法：
  - scheduler 通过 selector registry 加载当前正式配置；
  - 当前正式配置默认 `lgbm_ranker_enabled=true`；
  - 正式 selector 分数口径已接到 `selector_score_return_blend_v1`。
- 当前 fallback 读法：
  - `StockSelector._select_stocks_traditional()` 仍保留：
    - LGBM 不可用；
    - 模型缺失；
    - 评分失败；
    - 配置关闭；
    时回退到传统 lane。
- 当前结论：
  - 旧 daily_basic 筛选只应再承担 fallback 角色，不应继续承担正式 admission gate 角色。

### 9.2 第 2 步：文档与治理口径降级

- 已完成本轮文档收口。
- 新固定口径：
  - `daily_basic` 旧基本面硬门槛 = `legacy/fallback-only`
  - 不再把它描述成正式 selector 主链同级能力
  - 后续若继续治理，优先做调用面收缩，不优先调阈值、调公式

### 9.3 第 3 步：代码中显式降级为 legacy/fallback-only

- 当前状态：
  - 已完成。
- 本轮目标：
  - 不改正式选股结果；
  - 只补显式 diagnostics / 契约边界。
- 最小实现口径：
  - 传统 lane 被触发时，必须留痕：
    - 当前运行路径是 `legacy_traditional_fallback_lane`
    - `legacy_fallback_active=true`
    - 给出 fallback 原因
  - LGBM 正式主路径被触发时，必须留痕：
    - 当前运行路径是 `formal_lgbm_ranker_primary`
    - `legacy_fallback_active=false`
- 当前价值：
  - 后续可以直接统计正式运行是否仍在掉回 fallback；
  - 为第 4 步物理删除提供真实证据，而不是凭直觉删。
- 已落地代码事实：
  - 文件：
    - `strategies/stock_selector.py`
  - 已补运行路径留痕：
    - `selector_runtime_path`
    - `legacy_fallback_active`
    - `legacy_fallback_reason`
    - `legacy_runtime_path_status`
    - `legacy_fallback_fundamental_contract_mode`
  - 已补轻量统计沉淀：
    - `formal_lgbm_primary_count`
    - `legacy_fallback_count`
    - `legacy_fallback_reason_counts`
    - `selector_runtime_path_last`
  - 当前对外可读入口：
    - `get_last_selection_payload()`
    - `get_performance_report()`
    - `get_status()`
- 当前验证保护：
  - `tests/unit/strategies/test_stock_selector_selection_scoring.py`
  - 已锁定：
    - LGBM 主路径时写 `formal_lgbm_ranker_primary`
    - fallback 路径时写 `legacy_traditional_fallback_lane`
    - `legacy_fallback_active` 与 `legacy_fallback_reason` 语义
    - 轻量统计累计语义

### 9.4 第 4 步：物理删除

- 当前状态：
  - 未满足删除条件，不得伪装为已完成。
- 当前阻断条件：
  - `StockSelector` 仍定义了合法 fallback 语义；
  - `team_gate_long_window_compare_service` 等研究、回放路径仍复用 selector；
  - 单测仍显式依赖：
    - `test_stock_selector_fundamental_filter_contract.py`
    - `test_stock_selector_explorer.py`
    - 多个 stable / trend / opportunistic zero-behavior fixture
- 只有同时满足以下条件，才允许进入物理删除：
  - 正式 scheduler 已证明不会再合法落回传统 lane；
  - Team Gate、tools、replay 场景已改成 fail-fast 或显式新入口；
  - fallback 相关测试已迁移为：
    - fail-fast 契约
    - 或单独 legacy 兼容测试
  - 删除后不会把 “LGBM 不可用” 从可诊断降级成静默坏结果。
- 当前结论：
  - 本轮真实可完成的是第 1-3 步；
  - 第 4 步保留为后续实施门槛，不得为了“看起来收干净”提前硬删。
