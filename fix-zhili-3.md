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
  - `P2` 首轮只做职责切片草案，不碰正式下载语义；
  - `P3` 当前先保留观察，不默认进入下一轮执行。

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
  - 先把 `P1/P2/P3` 保留为候选专题，不直接开工。
- 第二步：
  - 若用户同意，优先对 `P1` 做一次更细的只读梳理：
    - 生产者；
    - 消费者；
    - 返回结构；
    - 最小回滚路径。
- 第三步：
  - 再对 `P2` 做职责切片草案，但先不挪代码。
- 第四步：
  - `P3` 只在选股主线需要继续推进时，再结合 `fix-celue-1.md` 单独开专题。
- 以上顺序不建议调换；除非后续出现新的正式证据，证明 `P2` 或 `P3` 比 `P1` 更急迫且边界更可控。

## 8. 建议的后续使用方式

- 本文档适合作为“多轮审核前的候选池”。
- 后续每轮只做两件事之一：
  - 补证据，删掉不值得立项的点；
  - 把一个专题收窄成可执行的最小治理任务卡。
- 不建议把本文档继续扩成“大而全历史问题大全”。
- 默认目标不是“记录所有问题”，而是筛出少数真正值得动手的点。
