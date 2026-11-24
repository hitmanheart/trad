# 仓库入口与根目录文件说明（SSOT）

- 目标：让协作者快速判断`哪些文件是运行入口/关键工具/可再生产物`，减少误删与脑裂实现。
- 约束：本文件只描述事实与约定，不改变业务语义。

## AI-first 治理读法

本项目不要求协作者记住 `tools/` 的全部脚本。新任务先由 AI 按本文件、`PROJECT_CONTRACTS.md` 和主题 howto 判断唯一可复用入口，再检查实际调用方；`tools/readme-tools.md` 只是按需查找，不是第二套主流程。`tools/repo_governance_index.json` 仅为机器校验辅助，不是新增业务入口。

- 没有 registry、manifest 或专用 resolver 明确引用的历史产物，一律只能做诊断，不能作为当前选型、归因、晋级或收益结论。
- 入口出现重复时，先合并文档指向和调用关系；没有当前消费者的脚本进入退役候选，不因“文件还在”继续维护。
- 正式、研究、诊断边界由 AI 做调用链审查，由现有运行时护栏和测试做最后阻断；不再为每类历史目录新增一套治理脚本。

## 运行入口（Entry Points）

- `app.py`
  - 职责：Web 启动包装入口；默认或显式 `--web` 都会启动 Streamlit（见 `web_ui.py`）。

- `web_ui.py`
  - 职责：Streamlit Web UI 入口脚本（页面渲染 + 后台服务异步启动）。
  - 依赖：被 `docker-compose.yml` 的 `app` 服务以 `streamlit run web_ui.py` 方式启动。

- `bootstrap_app_services.py`
  - 职责：跨层组合根（Composition Root）辅助注册。
  - 说明：为避免违反分层依赖合约，该文件刻意放在根目录（不属于 zui/zservices/zcore/zinfra 任一层包）。

- `docker-compose.yml`
  - 职责：容器编排入口（api/app/scheduler/mongo/redis）。

- `zservices/jobs/data_update_scheduler/__main__.py`
  - 职责：唯一正式 scheduler 常驻进程入口。
  - 运行口径：由 `docker-compose.yml` 的 `scheduler` 服务使用 `python -P -m zservices.jobs.data_update_scheduler` 启动；`scheduler.py::DataUpdateScheduler` 是实现类，不是第二个进程入口。
  - 源码边界：正式进程从镜像内 `/opt/trad_release` 加载代码，宿主工作区 `/app` 只承载数据与持久化产物。

## 产物用途与目录边界（当前事实）

本节是新人和 AI 处理生成物时的第一张地图。目录名只用于导航，正式加载必须继续通过 registry、manifest 或专用 resolver；不得按文件名、修改时间或“最新存在的文件”猜测正式身份。

离线评估产物的加载边界统一调用 `zservices/trading/offline_eval_history_source_policy.py`：身份由 `resolve_offline_eval_artifact_identity` 读取，路径由 `resolve_offline_eval_artifact_path` 按 `active/history` 视图选择。缺失或非法身份统一降为 `unknown_unclassified`，不得再按 plan_root、runtime_channel 或根级旧用途字段猜成正式；这些上下文只允许由现行 writer 在生成物落盘前一次性写成显式身份。当前消费者只能读取 active protected identity，历史消费者只能读取明确身份的 history；不能把 history 文件提升为当前方案或当前资格。

### 当前实现状态

- 这套设计在业务语义上足以覆盖正式、研究、活动历史、可重建历史和临时运行态，但当前实现仍处于渐进收口，不能宣称已经完成物理统一。是否完成只看三个可验证条件：主要 writer 只写登记路径、主要 consumer 只通过 registry/manifest/resolver 判定身份、退役路径守卫与正式调度周期都证明旧根不再生成；只写目录表不算完成。
- 已确认的硬护栏：正式 replay 不把全局 `runtime_data/trading_plan_offline_eval_last.json` 当作 writer；研究态历史表现输入只允许写入本次有效计划根下的 `research_inputs/fair25d_evidence_seed.json`，且研究通道必须有独立 `runtime_channel`。
- 仍存在的历史命名债务：`runtime_data/tmp/rl_manual_compat_training*` 是当前仍可显式调用的正式专项训练外壳，不是历史回退入口；`compat` 只是名称误导，不能按历史垃圾删除。其重命名需要先迁移 CLI、UI、任务状态、诊断和测试消费者。
- replay 隔离根不再新写 `runtime_data/trading_plan_offline_eval_last.json` 这一历史文件名；已有历史 replay 内的同名文件只按原 report/manifest 追溯，不设兼容 fallback，也不得提升为全局 latest/history、正式冠军或默认回退。
- 当前 production-aligned replay 的计划根有两种同源物理表现：CLI 的 base root `runtime_data/production_aligned_replay_generated_plans/`，以及按 `runtime_channel` 派生的 `runtime_data/production_aligned_replay_generated_plans__<runtime_channel>/<request_fingerprint>/`。后者是当前研究/fair25d 运行态，不是历史残留；用途仍须由 replay request、receipt 和 report resolver 判定。
- 因此当前状态是“核心写盘边界已加护栏，目录物理统一尚未完成”，不能宣称所有代码都已经只通过统一路径构造器输出。

| 用途 | 当前主要位置 | 允许的消费者 | 清理原则 |
| --- | --- | --- | --- |
| 正式当前 selector | `runtime_data/stock_selector_registry__global.json` 逐席指向的 selector manifest 和模型目录 | 正式 selector / 交易计划 | registry 文件由现有原子写入器替换，并由 `runtime_data/tmp/locks/stock_selector_registry__global.lock` 串行保护完整读改写；可按文件内 history 历史 current 条目人工回滚；这不表示 latest/history 两个文件具备跨文件事务；不得手删 current 文件 |
| 正式当前 RL | `runtime_data/trader_rl_incumbent_registry.json`、`runtime_data/training_runs/<run_id>/manifest.json` | RL serving、正式计划 | 正式加载只以 registry 和逐席 manifest 为准；serving snapshot index 只作恢复、导出和一致性核验，不得按目录 mtime 选冠军 |
| 正式下游事实 | `runtime_data/accounting/`、正式计划与正式执行读板 | accounting、计划、执行安全链 | 账户 reset 只按 reset 契约处理；不得用 replay/paper 文件替代正式账本 |
| 候选 / 研究 / shadow | `runtime_data/research/`、`runtime_data/experiments/`、`reports/research/` 及带 `candidate`、`shadow`、`offline_compare` 或隔离 channel 的路径 | 明确的 research、shadow、compare、replay 工具 | 每个任务必须有 manifest/summary 或隔离 runtime root；不得写正式 registry、serving、账户、订单或正式 latest |
| 当前受保护研究证据 | current fair25d resolver 指向的 selector snapshot、research account、replay report 与冻结输入闭包 | 显式 fair25d、paired compare、晋级审计 | 受保护不等于正式 serving/current；只按 resolver 和 fingerprint 读取，不按 mtime 猜测 |
| 活动正式历史 | `runtime_data/stock_selection_history/`、正式 replay history、账户 events 与正式计划历史 | 正式 selector、replay resolver、accounting、T+1 执行与审计 | 有活动消费者或 current resolver 时不得按通用保留期删除 |
| 已退役历史证据 | 无 current resolver、无活动消费者、无冻结引用的 `*_history`、旧归档和迁移证据 | 历史解释或迁移复核 | 长期结论迁入正式契约后可进入 retention dry-run；目录名含 history 不能单独证明可删 |
| 临时 / 混合运行态 | `runtime_data/tmp/`、Python `__pycache__/` | 运行进度、回执、probe 和可重建诊断；`tmp/structure_intent_fullscope/` 是受契约保护的正式 LGBM 上游供给例外 | `tmp/` 不是整体可清理区；按子路径契约和消费者闭包清理，不得把临时文件当正式身份 |

### 当前 writer matrix（代码输出核对表）

| 业务链 | 当前生产者 | 真实输出路径 | 身份判定与消费者 | 禁止回流 |
| --- | --- | --- | --- | --- |
| selector | `scheduler_stock_selection`、`scheduler_selection_mixin`、`lgbm_training_runtime` | latest/history：`runtime_data/stock_selection_by_trader.json`、`runtime_data/stock_selection_history/`；candidate：`runtime_data/candidate_symbols_by_trader.json`、`runtime_data/candidate_history/`、`runtime_data/candidate_shadow/`；registry/status；模型 `models/stock_selection_lgbm_ranker/`；manifest `runtime_data/stock_selection_lgbm_ranker/` | selector registry 的 `current.metadata.manifest_path_by_trader / selector_model_matrix_by_trader`、逐席 manifest；顶层 manifest 只表示最近 adopt 事件；正式选股和交易计划读取 resolver 绑定版本；RL formal 默认显式绑定按 `as_of_date` 的 `candidate_history`，仅在 CLI 明确声明 current-selector 研究/公平快照时读取隔离 current snapshot | 不按 mtime/目录最新模型；不回退旧规则选股；candidate latest 不冒充按日期冻结的 formal 快照 |
| style-fit shadow | `style_fit_shadow_training_service`、`style_fit_shadow_report_service` | 模型 `models/style_fit_shadow_supervised/`；manifest `runtime_data/style_fit_shadow_supervised/`；读板 `runtime_data/tmp/style_fit_shadow_report_last.json` 与 history | 周训练、selector registry 扫描、ContextHub 与只读诊断 | 当前仍有生产者/消费者，不能因名称含 shadow 或位于 tmp 就直接清理 |
| RL | `zservices/training/rl_training_runtime.py`、统一 scheduler/CLI 编排 | run：`runtime_data/training_runs/<run_id>/`；registry：`runtime_data/trader_rl_incumbent_registry.json`；快照索引：`runtime_data/model_snapshots/rl_trader/`、`serving_model_snapshots/rl_trader/`；history：`runtime_data/training_history.json`；progress/active/batch：`runtime_data/tmp/rl_training_progress/`、`runtime_data/tmp/active_training_tasks.json`、`runtime_data/tmp/rl_training_batch_last.json`；回执：`runtime_data/tmp/run_receipts/`；homogeneity：`runtime_data/tmp/rl_training_homogeneity/` 与 `_last.json`；run 内 `formal_reference_eval/`、`policy_raw_compare/` sidecar | 四席 incumbent registry、completed manifest；正式 serving/计划读取 registry；snapshot index 只作恢复与一致性核验；单次 replay 只产 `replay_window_coverage_facts` 原始覆盖/身份事实，配对 policy-RAW compare 只产一次 `policy_raw_fairness_qualification` canonical；batch/homogeneity/sidecar 只服务编排、评估和审计；RL 总览忽略显式 `mode=smoke` 的共享 latest 指针，改读正式批次 | `rl_training_batch_last.json` 只是批次读板；不把 manual compat 运行态、snapshot index、显式 smoke/research pointer 或 sidecar 当 incumbent/latest |
| official replay 读板 | `production_aligned_replay_service` | `runtime_data/production_aligned_replay_last.json`、`production_aligned_replay_history/`、`production_aligned_replay_runtime.json`、`production_aligned_replay_generated_plans/` | replay request/receipt 与 runtime status；只服务显式回放，不是 selector/RL/formal current | 不覆盖正式计划、账户、selector/RL registry 或 serving |
| research replay / fair25d | `production_aligned_replay_service`、scheduler fair25d runner | `runtime_data/research_current_selector_snapshots/<channel>/<fingerprint>/`、`research_accounts/`、`production_aligned_replay_generated_plans__<channel>/<fingerprint>/`、`production_aligned_replay_history__<channel>/` | request/receipt、runtime channel、fingerprint 和 current fair25d resolver；rolling account 使用 seed v2 并绑定 `lane_id + seed_state_digest`；只读 replay/fairness/归因 | 不写或落入正式 `runtime_data/accounting`；不同 F/R/A lane 不共享账户根；不写全局 `trading_plan_offline_eval_last/history`；不把旧 channel 当 current |
| research / experiments | Optuna、只读诊断、offline compare、research runner | `runtime_data/research/`、`runtime_data/experiments/`、`reports/research/`、facts-only trade-gate compare histories；模型只能写各任务 manifest 明确声明的隔离 model root | 对应任务 manifest/summary、UI 研究读板与人工复核；无正式消费者 | 不写正式 selector/RL registry、serving、账户、订单；无 manifest 的 `models/research/` 不视为当前入口 |
| AI 组合决策 P0 输入 | `zservices/preflight/ai_trading_decision_request_service.py::build_ai_trading_decision_request` | 显式消费 Phase 2 producer 生成的 A-track fallback RAW plan、隔离 A account root/exact-date snapshot、canonical selector 和 exact-date canonical candidate history；同 cutoff 可选读取 exact-date `stock_behavior`、fullscope `structure_intent`、全局 `sector_resonance_daily`，并直接从最近 61 个 exact-as-of `stock_daily/daily` 快照投影 eligible symbols 的最小复权价格位置；同日 stock-watch report/receipt 身份匹配时，只给 rank 21..28 discovery 交集附加历史分布与触线证据；只投影 Top20 + 持仓 + 完整 policy RAW active-slot 股票 + 每席 rank 21..28 discovery 候选后返回内存 compact request，`write_performed=false` | `ai_trading_decision_shadow_service` 的唯一日级 prepare 与人工 no-write 验收 | discovery 缺失/非法时回退 Top20+持仓+完整 policy RAW active-slot 股票并显式 gap；watchlist 不扩大 universe；不读 candidate latest，不从 formal plan/正式账户提取 RAW 或账户，不调用旧 `cloud_review` payload/replay runner，不读 formal targets/orders/未来字段，不把 fullscope 原包送入模型，不新建行情 producer/缓存，不写正式计划、账户、registry、latest/history/manifest；核心 A 输入缺失时 fail-closed，可选证据缺失时显式 gap |
| AI 组合决策 P1 输出契约 | `config/schemas/trading_decision_v2.schema.json`；`ai_trading/skills/{stock-discovery,market-research,trading-decision}/` | v2 机器 schema 是当前结构化输出唯一可执行契约；三个每日 skill 依次负责本地有界发现、有界外部取证、四席候选判断和统一 A 账户最终组合，v1 仅作旧历史只读兼容 | P1/P2 host runner、Docker validator、target compiler、forward evaluation 与 AI UI | discovery 只能来自请求内每席 rank 21..28 候选；外部事实冻结到同一响应；账户级增仓必须通过独立证据、个股证据、反证、失效和现金比较校验；compiler 不替 AI 合并或缩仓，不作为正式 F 计划、订单或收益证据 |
| AI 组合决策 P1 目标编译 | `zservices/trading/ai_trading_decision_plan_compiler.py::compile_ai_trading_decision_target_plan` | 只返回内存 `ai_research_target_plan_v1`，逐席校验 AI 目标、`ai_discovery` 来源、持仓/RAW 覆盖和暴露约束，并在异常时读取同一 compact request 的 policy RAW fallback；`write_performed=false` | Phase 2 shadow 的隔离 paper 计划和 UI 技术差异读板；无正式消费者 | 不设固定 discovery 数量限额；fallback 不含 discovery；不生成正式订单/成交，不猜次日可执行事实，不调用正式 writer、ledger、registry 或任何正式 latest/history/manifest writer |
| AI 组合决策 P1 exchange | `config/ai_trading_decision_policy.json`；`zservices/preflight/ai_trading_decision_exchange_service.py`；`tools/run_ai_trading_decision_exchange.py`；`tools/windows/run_ai_trading_decision_host.ps1` | 唯一研究根 `ai_trading/runtime/` 下的 immutable outbox、不可信 inbox、Docker `validator_receipt`、validated history/manifest；模型访问按统一 `transport + provider + model` 身份接在 host adapter 边界，当前只实现 Codex/GPT；正式 plan export 只在统一 policy enabled 且唯一日级 producer 已生成 A fallback/account 后 best-effort 发布 outbox；普通盘前 host 每次领取前先编排 Docker producer 幂等确保当日执行日已有当前 policy/bundle outbox | 只有 Docker validator/编译器可把 inbox 发布为 validated target；Phase 2 隔离 paper/UI 消费 validated history；未来 Claude/第三模型 adapter 复用同一 exchange，不复制业务链 | 发布失败不影响正式 plan export；scheduler 不调用模型、不读 inbox、不做 response validation；host runner 不读取或拼装正式账户/RAW/request，只把执行日交给 Docker ensure 后消费 outbox；Docker finalizer 才能写 validated research plan/account 边界；不复用 `cloud_review` provider/config/payload/history |
| AI 组合决策 P1 技术差异读模型 | `zui/services/ai_trading_decision_read_model.py::build_ai_trading_decision_technical_difference_view_model` | 当前 v4/v2 在账户层展示统一 A 持仓与 `portfolio_targets`，逐席层只比较同单位 RAW/AI/compiler 候选意图；不要求逐席 RAW 覆盖统一 A 持仓，也不伪造 formal 到席位尺度。旧 v3/v1 不可变历史按原 current/scale 语义只读兼容，版本不可交叉；同时返回候选来源和未采纳原因，`research_only=true`、`write_performed=false`、`performance_evidence=false` | P1-6 技术验收与 Phase 2 UI research detail；不是建议 producer | 不读文件、writer、ledger、registry，不计算收益，不写 runtime/latest/history/manifest；日期、fingerprint、版本或对应 RAW 完整性不一致时 fail-closed |
| AI 组合决策 Phase 2 UI resolver | `zui/services/ai_trading_decision_data_service.py::resolve_ai_trading_decision_research_view_for_date` | exact-date validated A target、双栏 AI 目标读模型和折叠技术差异；核心 validated 身份/selection 通过即 ready，技术差异仅作 best-effort 只读诊断并可独立 `unavailable` | `trading_plan_page`；仅 policy enabled 且 exact-date manifest/digest/track/research identity/selection 全部通过时可见；技术差异缺口须显式提示 | 不读 latest 跨日回退，不重算目标，不生成订单/成交/收益，不直接依赖 `zservices`，不因技术差异缺口隐藏 AI 主计划，不写任何状态 |
| AI 组合决策 Phase 2 日级 shadow | `zservices/preflight/ai_trading_decision_shadow_service.py`；`tools/run_ai_trading_decision_shadow.py` | 唯一编排 F RAW 投影、A seed/连续账户、同日 policy RAW、A fallback/validated paper plan、次日计划选择和 outbox/finalize；A exact-date 账户形成后、request 冻结前在同一 research root best-effort 维护 stock-watch；复用现有 plan generation、policy RAW adapter、OrderBuilder、named-seat execution 与账户 ledger | 正式 plan export 成功后的 best-effort prepare；Windows host runner 后的 Docker finalize-pending | 只写 `ai_trading/runtime/` 或 `ai_trading/test/**` 对应 research root；watch 失败只形成 warning/gap；不新增独立 watch 任务、撮合/账本/收益/selector replay，不写正式计划、账户、registry 或模型产物；迟到 AI 不得改写已封存执行 |
| AI 组合决策 Phase 2/3 前瞻评价 | zservices/preflight/ai_trading_decision_forward_evaluation_service.py::build_ai_trading_decision_forward_evaluation；tools/show_ai_trading_decision_forward_evaluation.py | exact-date 只读 F/A 账户快照与 fill、R RAW 计划投影、A selection/outbox/manifest；冻结完整模型与 bundle 身份，分离 outcome/AI 调用/fallback，按实际执行订单识别修改并归因实际执行的 discovery 席位标的；固定 5/20/60 检查点，其中 5 日仅技术与风险观察，20 日首次效果判断，60 日使用三个非重叠 20 日窗做稳定性复核 | 人工/自动只读研究读板；无正式消费者 | 不把仅有目标但未形成订单的 discovery 计为执行；不写报告或账户，不混 policy/模型/skill/schema 身份，不删除失败日，不另算撮合或收益，不用 5 日盈亏判断 alpha，不让后续日改写早期窗口，不在窗口成熟前产生正式候选结论 |
| AI 组合决策复盘与交易体系 | `ai_trading/skills/performance-retro/SKILL.md`；`ai_trading/system/trading_system.md` | 只消费冻结的 F/A 前瞻账户评价、R RAW 动作归因与规则历史；按分析质量、AI 改动和执行结果分层归因，可对已有 `stock-discovery`、`market-research`、`trading-decision` 或交易规则形成候选/试用/生效/降级/退役建议 | 人工复盘和后续独立复盘调度；不进入每日 runner | discovery 改进必须基于实际执行证据，不把提名或调用当 alpha；不自动修改 skill/规则，不从单日或未成熟窗口推广规则，不接正式 F 轨、订单、账户、训练、registry 或 latest |
| AI 周/月复盘发布 | `zservices/preflight/ai_trading_performance_retro_service.py`；`tools/run_ai_trading_performance_retro.py`；`tools/windows/run_ai_trading_performance_retro_host.ps1`；`tools/windows/register_ai_trading_performance_retro_tasks.ps1` | Docker 按正式交易日历冻结触发周期和“同一 policy 连续段累计到周期末”的 F/A 账户 evidence 与 R RAW 动作 evidence；独立 GPT runner 调用 `performance-retro`；Docker schema/身份验证后发布 validated review/report/manifest | 周/月 SYSTEM 研究任务和人工治理；来源用户仅可查询/启动任务 | AI 失败只保留 partial 确定性报告；不另算收益、账户或日历，不进入每日 runner，不自动修改 skill/交易体系，不接正式 F 轨 |
| AI 按需离线研究 | `ai_trading/skills/offline-research/SKILL.md` | `industry-chain` 做 BOM/供需/真实业务映射与候选发现；`trading-method` 做原始材料核验、本地历史证伪、适用状态与前瞻验证设计 | 仅人工按需研究；输出候选供后续独立评审 | 不读取/复制 `trading_system` 运行数据或规则，不进入每日 A 轨，不自动发布规则、候选股票或账户动作 |
| AI 组合决策 Windows 调度 | `tools/windows/register_ai_trading_decision_task.ps1`；`tools/windows/run_ai_trading_decision_host.ps1` | 注册/执行单一主机任务：普通盘前领取前先编排 Docker producer 按当日执行日幂等 ensure current outbox，再只消费 `ai_trading/runtime/` 或显式 `ai_trading/test/**`；当前 Codex/GPT adapter allowlist 读取固定用户 provider 身份和 `TRAD_TUSHARE_MCP_URL`，生成只含三个冻结每日 skill、单一受限 `tushareMcp`、一次有界 native web-search 与 output schema 的临时最小 `CODEX_HOME/workspace`，生成不可信 inbox 后调用 Docker validator/finalizer；网页搜索只用于正常盘前外部取证，浏览器自动化、computer-use、shell 和授权补跑外部工具均关闭 | Windows Task Scheduler；唯一任务以 SYSTEM/ServiceAccount 运行并允许未登录执行，注册入口非管理员启动时自动请求一次 UAC，用户确认后完成注册；注册完成后日常运行不依赖人工 CLI；当前用户与 SYSTEM 复用同一 runner；网络类失败只允许在同一 execution date 的盘前窗口和 deadline 内按 policy 有限重试，deadline 后终态失败并封存 fallback | 不复制当前用户任务，不向普通用户授予修改/删除任务权限，不读取正式 scheduler request，不复制用户全量配置/其他 MCP/hooks，不保存 key/URL，不直接写 validated plan/account；当前不调用 Claude；停用或 policy 漂移会安全终止运行中模型子进程；UAC 被取消或非交互环境无法提升时明确失败，不绕过 UAC |
| AI 运行环境开机启动 | `tools/windows/run_ai_trading_docker_bootstrap_host.ps1`；由 `register_ai_trading_decision_task.ps1` 同步注册 | 当前用户 S4U 非交互任务在 Windows 启动后调用官方 `docker desktop start`；不保存用户密码，Docker 已可用时幂等退出；只写 `ai_trading/runtime/automation/docker_bootstrap_last.json` 状态回执。先限时查询本机 Docker Desktop Linux Engine 版本，已就绪则结束，未响应则尝试官方启动。启动命令及启动后引擎复核各自设限，失败写原因并以非零退出，由原计划任务配置处理重试 | Windows Task Scheduler 与 Docker Desktop；Docker 引擎恢复后由 Compose 既有 `unless-stopped` 策略恢复原有容器 | 不是第二个 AI 决策任务，不生成交易输入/输出，不执行 `docker compose up` 覆盖用户手工停止状态，不保存凭据，不替代容器健康检查 |
| AI legacy 一次性清理（已退役） | `ai_trading/runtime/automation/legacy_cleanup_completed.json` | 固定 9 个迁移前账户、计划和选择目录已于 2026-09-18 物理删除；完成回执是唯一历史证据，被删除路径不得恢复 | 无运行消费者；数据健康任务不再调用一次性清理 | 不新增清理入口，不读取或修改当前 F/A 账户、R RAW 投影、selection、正式计划、模型 registry 或调度 |
| formal downstream | scheduler 的 `TRADER_PLAN_EXPORT` 只负责编排；`trading_plan_generation_service.py` 是唯一计划业务生成入口；后续 T+1/accounting 独立消费 | `reports/trader_plans/<date>/trading_plan_final.json`、baseline/summary/CSV；`runtime_data/trader_plan_summary.json`、`runtime_data/accounting/`、`cache/data/data_update_history/` task history、task requests/receipts | formal plan resolver、account epoch/events/snapshot、scheduler receipt、T+1 执行与 UI | 不把 scheduler handler 当第二个计划生成器；不用 research/paper/replay 账本替代正式账户或订单事实；不向 `cache/runtime_data/` 双写 |
| account reset archive | `trading_account_reset_service` | `runtime_data/reset_archives/trading_reset_*/`，包括归档的 `reports__trader_plans` | reset 审计、显式 score-return 历史计划解析、held-action 证据工具 | 不是当前账户 SSOT；消费者关闭且长期结论迁移后才可进入 retention 清理 |
| candidate governance 读板 | candidate generation governance scheduler | `runtime_data/candidate_generation_governance_last.json`、`runtime_data/candidate_generation_governance_history/` | UI 人工评审与治理任务 metadata | 不从 scheduler `history_dir` 反推 runtime 根；不写 `cache/runtime_data/` |

新代码先落到本表已有 writer 和路径；若无法说明 producer、identity、consumer、退役方式，只允许 no-write 研究输出，不得创建新的 runtime 根。代码中的旧 `trading_plan_offline_eval_*` reader 仅可服务显式隔离输入或拒绝旧来源，不能成为默认 writer/fallback；当前正式证据必须走 current fair25d resolver。

当前尚未完成统一的物理目录迁移，因此不要自行新建 `formal/`、`research/` 第二套源码或运行主链。后续若采用统一产物生命周期身份，应先复用现有 manifest / resolver，在加载边界一次判定，再逐域迁移目录；在此之前，以上表格是导航和清理依据，不是允许新增平行路径的理由。

以下对象属于当前正式身份的最小集合：正式选股快照、正式计划、scheduler request/task/receipt、单日执行回执、selector registry、已生效 selector 晋级回执、四席 RL incumbent registry、逐席 completed manifest、serving snapshot、正式账户 epoch/events/snapshot。current-incumbents fair25d resolver 指向的是“当前受保护研究证据”，用于公平比较与晋级审计，不等于正式 serving/current。其他生成物默认按候选、研究、回放、历史或临时处理，除非专用 resolver 明确证明其用途。

生命周期概念只沿一条线解释：`created -> provisional -> completed -> candidate/frozen_evidence -> registry/serving current -> superseded -> retired -> cleanup_candidate`。这是跨产物的阅读顺序，不是共享 schema 或要求新增统一 `lifecycle` 字段；目录、`*_last`、mtime 和文件名只提供位置或时序线索，每次加载必须以各自已有的 registry、manifest、request/receipt 或专用 resolver 在边界一次判定用途。

### 路径状态（禁止按名称猜新旧）

| 状态 | 当前代表路径 | 约束 |
| --- | --- | --- |
| 当前可写 | `runtime_data/training_runs/`、`runtime_data/stock_selection_history/`、`runtime_data/production_aligned_replay_generated_plans/`、`runtime_data/research_current_selector_snapshots/<channel>/<fingerprint>/`、`runtime_data/research_accounts/`、`runtime_data/production_aligned_replay_generated_plans__<runtime_channel>/<request_fingerprint>/`、带独立 channel 的 `production_aligned_replay_*` | 这些是当前代码仍在使用的路径；研究输入目录只允许显式 replay/fair25d channel 写入。即使名称较早，也不能在消费者迁移前擅自改名；写入后必须由 registry、manifest、request fingerprint 或 channel 证明用途 |
| 历史只读 | 已登记的历史快照、归档和研究摘要 | 只能用于历史解释、审计或可重建研究；不得因为被文档提及而恢复为 current |
| 禁止回流 | 旧全局 `runtime_data/trading_plan_offline_eval_last.json`、`runtime_data/trading_plan_offline_eval_history/`、replay 隔离根内的同名旧输入、`cache/runtime_data/`、`runtime_data/tmp/delete_*`、`runtime_data/tmp/rl_high_budget_training/`、已清空的 `runtime_data/compat_*_history/` | 这些路径已退役、属于错误双写根或仅为删除审计；不得成为新的 writer、fallback、latest 或长期研究根。历史 replay 内的同名文件只按原 report/manifest 追溯，不得冒充当前入口 |
| 当前专项训练运行态 | `runtime_data/tmp/rl_manual_compat_training*` | 仅由显式专项训练入口及其状态读板消费；不得作为 incumbent、latest 模型或晋级证据。名称重命名前必须完成消费者迁移 |
| 历史研究闭包 | `models/research/` 及其对应旧 `runtime_data/research/selector_short_confirmation_*` manifest/report | 不得作为当前入口或新任务输出根；旧模型与引用它们的研究 manifest 必须作为一个闭包进入 retention dry-run，确认无需保留后一起删除，不能只删一边 |
| AI 决策工作区 | ai_trading/ | skills/ 是七个 AI 职责的唯一源码根；runtime/ 是 A 轨唯一运行根，包含 manifest、outbox/inbox、history、A 账户、A 计划、R RAW 投影、选择、执行快照、关注股与复盘产物；R 只保存 RAW 计划投影，不保存运行账户；测试必须使用显式 test root，禁止散落到旧 cloud_review_* 或 runtime_data/tmp/ |
| AI 决策 skill 与 schema | `ai_trading/skills/{stock-discovery,market-research,trading-decision,stock-watch,performance-retro,independent-opportunity-research,offline-research}/`；`config/schemas/{trading_decision_v1,trading_decision_v2,ai_trading_performance_retro_v1}.schema.json` | 每日本地发现/取证/裁决、非持仓关注研究、事后复盘、独立机会研究与按需深研分责；新每日输出只认 v2 schema/validator，v1 仅供旧历史兼容，retro 只认独立 schema/validator，stock-watch 不生成订单，独立机会研究和离线研究不进入当日输出 bundle |

物理目录不是生命周期 SSOT。同一个当前路径内可以同时存在正式引用、冻结证据、可重建研究和临时垃圾；加载器必须在 registry / manifest / 专用 resolver 边界一次判定，不能把“目录存在”解释为“仍然有效”。反过来，目录名看起来较旧也不等于已退役；是否退役以上表和当前生产者/消费者闭包为准。

### 代码写盘护栏（当前必须执行）

- 这张目录表已核对 selector、RL、production-aligned replay 和正式账户的主要入口，但不代表 100 多个散布的 `runtime_data` 读写点已经完成统一迁移。现有当前路径（例如 `runtime_data/training_runs/`、`runtime_data/stock_selection_history/`、`runtime_data/production_aligned_replay_*`）在没有完成消费者迁移前继续使用，不能凭目录名称自行重命名。
- 新代码只能复用现有路径构造器、manifest、registry 或专用 resolver；不得新增 `runtime_data/tmp/delete_*`、`runtime_data/tmp/rl_high_budget_training/`、空的 `runtime_data/compat_*_history/` 或其他已退役临时根。兼容入口只能留在适配层，不能成为新的生产或研究写盘入口。
- `models/research/` 是已冻结的历史研究根；selector 研究任务若需要模型文件，必须写入本次任务 manifest 声明的 run-scoped 隔离根（例如任务自身 `runtime_data/research/<run>/models/`），不得用通用 `--model-dir` 把新模型写回该旧根。
- scheduler 运行快照必须通过 `snapshot_utils.get_runtime_dir(...)` 或业务专用路径构造器写入项目根 `runtime_data/`；`cache/runtime_data/` 是已确认的历史错误双写根，不得重新创建或作为 fallback。
- `runtime_data/tmp/` 是现有运行态的混合区，不是整体临时垃圾桶：`structure_intent_fullscope/` 由项目契约指定为 LGBM 正式上游供给，其他子路径仍需按各自生产者/消费者契约判断。新功能不得把模型、正式计划、账户事实或新的长期研究数据直接写到未登记的 `tmp` 子路径。
- 现有代码仍有少量历史物理路径，短期不做大搬迁；其约束方式是“路径冻结 + 产物身份在 manifest / resolver 边界判定 + 退役路径测试护栏”。因此新人或新 AI 不应只看目录名，也不能按 `latest`、mtime 或文件名猜正式身份。
- 新增或修改 writer 前必须先回答：它属于哪个 `runtime_channel`、写入哪个有效 run root、由哪个 manifest/receipt 证明完成、谁是消费者；无法回答时只能输出 no-write 诊断，不能写入 `runtime_data/tmp/` 或旧全局 latest/history。
- 清理模型、训练 run、selector snapshot、研究账户或 replay 目录前，先在 Docker/app 运行 `tools/build_model_asset_retention_index.py` 的 dry-run 索引；它复用 registry、manifest、current fair25d 指针和冻结任务引用分类，不是第二份正式 registry。`unreferenced_cleanup_candidate` 仍只是删除候选，必须再核验活动任务、Git 跟踪和外部消费者。
- retention 的 current 身份只从 selector registry 的 `current`、四席 RL incumbent 的 `manifest_path`、serving index 的 snapshot/manifest 路径和专用 current fair25d resolver 闭包提取；registry `history`、incumbent summary/promotion 中的旧 compare、以及 training manifest 内的历史 replay 引用不得因嵌套在 current 文件中升级为 current。全量索引不解析所有 training run；脚本会对原始删除候选做定向历史引用反查，命中后降级为 `historical_reference_rebuildable`。
- `runtime_data/tmp/rl_training_batch_last.json` 只是最近批次读板，不是活动任务或正式 current 指针；只有 `active_training_tasks.json` 中的活动任务、正式 registry、serving index 和 current fair25d resolver 闭包可以提升运行资产为 current。
- replay UI 只有在 runtime status 属于活动状态且 replay 锁存在时才显示“当前运行”；根级 official runtime 的终态文件只作为历史线索，不能证明当前任务仍在运行。
- production-aligned replay 正常返回后，runtime receipt 才标记 `phase=finished`；`KeyboardInterrupt` / `SystemExit` 必须记录 `status=interrupted`、`phase=interrupted` 后继续传播。部分 `progress` 和已生成计划不能单独代表 replay 完成，current fair25d 仍须由专用 resolver 验证完整报告、窗口覆盖和身份。
- 改动路径前必须同时更新本文件、对应生产者/消费者测试和 README 导航；删除目录前必须完成消费者扫描、活动任务核验和删除后扫描。这个顺序比单纯增加更多目录更重要。

## 开发便捷入口（Developer Convenience）

- `Makefile`
  - 职责：提供少量开发/验证快捷命令（例如 `make smoke` / `make safe`）。
  - 约束：不承载生产运行逻辑；生产入口以 `docker-compose.yml`、`app.py` / `web_ui.py` 和 scheduler package `__main__` 为准。

## 文档入口补充

- 当前正式总契约：
  - `docs/architecture/PROJECT_CONTRACTS.md`
- 当前主线实施入口：
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
  - `docs/architecture/TEAM_DECISION_FUSION_GUIDE.md`
- 当前模型/训练治理入口：
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - `docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`
  - `docs/architecture/RL_TRAINING_GOVERNANCE.md`
  - `docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md`
  - `docs/architecture/TRAINING_CONTAINER_ROUTING.md`
- 当前专题治理补充入口：
  - `docs/architecture/EXCEPTION_HANDLING_GOVERNANCE.md`
  - `docs/architecture/LOGGING_GOVERNANCE.md`
  - `docs/architecture/TRADING_PLAN_RUNTIME_ENTRY_MATRIX.md`
  - `docs/architecture/TRADE_GATE_GOVERNANCE.md`
  - `docs/howto/add_new_data_type_checklist.md`
  - `docs/quality/testing_workflow.md`
  - `docs/quality/quality_gates.md`
  - `docs/howto/evaluation_entrypoints.md`
- 当前设计候选/补强设计（非默认正式入口，但需要时可读）：
  - `docs/architecture/PANDERA_ROLLOUT_DESIGN.md`
- 文档入口健康约束：以上“当前”入口必须存在，且不得指向 `docs/archive/`、`docs/research/` 或 `docs/tech_debt/`；历史材料只能由 Archive 读法进入。回归测试为 `tests/unit/test_documentation_governance.py`。

## Archive 读法补充

- `docs/archive/*.md`
  - 只作为历史归档与迁移来路，不得作为当前正式实施入口；长期有效约束必须先迁入当前契约或正式专题文档。
  - 无当前消费者、且内容已被正式 SSOT 吸收的归档应删除；不得仅因“可能追溯”长期保留。
- `docs/architecture/*ARCHIVE*.md`
  - 虽然路径仍在 `docs/architecture/`，但当前语义同样按“历史追溯入口”理解。
  - 这些文件目前主要服务：
    - 历史主线来路追溯
    - 退役原因查询
    - 旧阶段设计压缩说明
  - 不得把它们直接当成今天的默认实施文档；当前实施优先读 `README.md` 和 `PROJECT_CONTRACTS.md` 点名入口。

## Coverage 可再生产物（不应留在根目录）

- 覆盖率产物已统一到 `reports/coverage/`
  - 聚合结果：`reports/coverage/coverage.xml`
  - HTML 报告：`reports/coverage/htmlcov/`
  - 宿主机 / 非 Docker 默认原始库：`reports/coverage/.coverage`
  - Docker 内默认 `pytest` 并发隔离分片：`/tmp/trad_coverage/.coverage.pytest.*`

## 根目录清爽策略（约定）

- 允许存在的根目录 Python 文件：仅`入口/组合根/极少量运行时补丁`。
  - 入口：`app.py` / `web_ui.py`
  - 组合根：`bootstrap_app_services.py`
  - 运行时补丁（如存在）：`sitecustomize.py`（用于路径/测试环境兼容）
- 任何测试产物、诊断输出、评估报告、覆盖率文件：必须落在 `reports/` / `runtime_data/` / `logs/` / `temp/` 等目录下。
