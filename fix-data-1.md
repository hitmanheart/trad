# 文件路径：fix-data-1.md
# 文件名：fix-data-1.md
# 文件职责：项目模块间数据输入输出依赖总梳理；回答“有哪些数据、哪些模块使用这些数据、字段如何流转、边界是否合理”。

# 项目数据总梳理（fix-data-1）

## 结论小结

- 结论：项目**有分散的数据治理文档和目录 SSOT**，但缺少一份以“模块间数据输入输出依赖”为主轴的总账；这份 `fix-data-1.md` 已调整为**模块数据 IO 依赖图**，生成物路径只作为定位证据。
- 现成相关文档：
  - `docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md`：数据存储、元数据、缺口治理的母文档。
  - `trad_data/unified/raw/DATA_CATALOG.md`：统一数据目录 SSOT，当前最接近“原始数据目录总表”。
  - `docs/howto/add_new_data_type_checklist.md`：新增数据类型接入清单，偏接入流程，不是总览。
  - `README.md`：当前正式入口和 runtime SSOT 索引。
- 当前判断：数据链路不是“没有”，而是**分层存在**；核心问题不是“生成了多少文件”，而是要看每个模块到底读了哪些数据、产出哪些字段、下游是否把字段用对。
- 2026-05-15 二次纠偏：用户真正关注的是**模块间交互数据字段**，不是生成物文件清单；所以本文后续重点应看“哪个模块读哪些字段、产出哪些字段、下游怎么解释这些字段”。
- 2026-05-21 三次纠偏：本文主轴固定为**模块间数据依赖是否合理**，重点回答上游数据是什么、哪个模块读取、输出给哪个模块、字段语义是什么、是否影响正式选股/仓位/订单/RL/评估/治理、是否存在研究字段回流正式主链。
- 2026-05-24 四次补齐：根据 `fix-zhishu-1` 这条线的已完成实施结论，补入 `INDEX_MINUTE_30M` 指数 30 分钟数据链路；该链路是统一 raw 数据 + metadata + MarketEnv facts-only / validation 读法，不是正式交易行为输入。
- 本文证据来源：
  - 文档入口：`README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md`、`trad_data/unified/raw/DATA_CATALOG.md`。
  - 历史实施归档：`docs/archive/fix-zhishu-1-archive.md`。
  - 代码入口：`config/data_download_config.py`、`share/types/business/data_types.py`、`zservices/data/*`、`zservices/market_env/*`、`zservices/trading/*`、`zservices/training/*`、`zservices/preflight/*`、`zservices/jobs/*`、`zui/*`、`tools/*`。
  - 本地事实：抽样检查 `trad_data/unified/raw/*`、`runtime_data/*_last.json`、`runtime_data/background_services/scheduler.json`。
  - 静态扫描：生产 `.py` 文件中命中数据路径的文件约 `241` 个、路径记录约 `927` 条，临时扫描结果写入 `runtime_data/tmp/fix_data_1_py_source_path_scan.json`。
  - 复核补强：`scheduler_workflow_factory`、`scheduler_training_mixin_market_env_training`、`stock_behavior_runtime`、`sector_resonance_daily_service`、`trading_plan_generation_service_*`、`trading_plan_contracts`、`context_hub_mongo_index_service`、`trad_data_asset_index_service`、`model_version_contracts`。
- 本次增量复核：`INDEX_MINUTE_30M`、`market_index_risk_facts_service`、`validation_report_service`、`UnifiedDataDownloadCore`、`data_download_web_service_helpers`、`PROJECT_CONTRACTS`。
- 2026-06-01 五次复核：按当前 README / `PROJECT_CONTRACTS.md` 修正 MarketEnv、market_breadth、sector_resonance、SectorEnv validation 与五轴口径；当前正式 MarketEnv 表达以概率分布、置信度、Top1-Top2 margin 与 raw index facts 为主，五轴候选仍是只读诊断，不得接正式交易、仓位、RL 或 Team Gate。
- 2026-06-01 六次口径复核：MarketEnv 5 个概率字段当前工程实现仍按同一组概率向量展开并计算 Top1/Top2，但业务读法不应简单理解为“五选一”。更合理的读法是：`trend_up / trend_down / neutral` 属于方向轴，`high_volatility / low_volatility` 属于波动轴，最终市场状态应优先看两轴组合与置信度，例如 `trend_down + high_volatility` 才表示“下跌较剧烈”。因此跨轴 Top1-Top2 margin 只能作为历史兼容/粗略不确定性提示，不能单独作为两轴判断质量的最终证据。
- 口径修正：本文是**模块交互数据总账**，不是每日 freshness / latest 状态表；每天变化的 `as_of_date / latest / generated_at / run_id` 只适合放在运行报告、validation stdout 或专项审计附录里，不作为主表字段。

## 0. 本文边界与纠偏

- 这份文档**不能声称已经人工逐行梳理整个项目所有模块的所有输入输出**。
- 当前完成的是：
  - 已识别正式数据层级；
  - 已识别主要采集数据类型；
  - 已识别主要派生产物；
  - 已按生产代码路径扫描出主要模块族的输入输出候选；
  - 已区分正式 SSOT、只读事实、shadow/research、临时缓存。
- 当前未完成的是：
  - 未逐函数确认每一个 `read_json / write_json / read_csv / to_csv` 的运行时分支；
  - 未逐个 UI 页面确认所有展示字段；
  - 未逐个测试 fixture 反推历史兼容产物；
  - 未对所有 `runtime_data` 历史目录做文件级保留/删除判断。
- 这些未完成项不属于本轮“模块级数据 IO 依赖图”的 100 分范围；它们属于后续“逐函数 IO 审计 / UI 字段审计 / 文件删除迁移审计”。
- 人话：这版目标是把“模块之间读什么、交什么字段、影响哪里、边界是否合理”补完整；它仍然不是“可用于删除/迁移任何数据文件的最终审计报告”。
- 二次纠偏后的人话：如果要服务开发决策，优先看**字段从哪个模块来、到哪个模块去、是否会影响选股/仓位/订单/RL**；路径和文件只作为定位证据，不是主目标。

## 1. 这份梳理怎么看“数据”

- **采集数据**：直接从外部 API、行情源、新闻源、政策源或回放输入拿到的原始快照。
- **派生数据**：基于原始数据、本地事实、模型或回测结果计算出来的 SSOT / latest / history / manifest。
- **研究/影子数据**：只读诊断、候选评估、shadow 结论、临时对照、回放沙盒结果。
- **高置信**：这里不是“预测一定对”，而是指：
  - 来源明确；
  - 字段稳定；
  - 可复现；
  - 写盘成功；
  - 有明确消费者边界。

## 1A. 模块间数据 IO 总图（本文主结论）

这张表是本文的主轴。生成物路径只用于定位证据，不代表本文关注“生成了多少文件”。

| 模块 / 层级 | 主要输入数据 | 主要输出给下游的数据 | 下游模块 | 是否影响正式交易 | 合理性判断 |
|---|---|---|---|---|---|
| 数据下载与统一存储 | Tushare/本地行情源；`DataType`；下载配置；交易日历 | 原始行情、财务、板块、资金流、可交易性快照；metadata 覆盖信息 | stock_behavior、MarketEnv、LGBM、TradingPlan、offline_eval、RL training | 间接影响全部正式链路 | 合理。唯一 SSOT 是 `trad_data/unified/raw`，不能新建第二套行情事实源 |
| stock_behavior 派生层 | `stock_daily`、成交量/换手/波动等历史窗口 | `behavior_*` 与 energy profile 字段，例如 `volume_ratio_10v10 / energy_confirm_uptrend / energy_stall_risk / quiet_pullback_quality` | LGBM、RL、只读解释 | 影响选股和 RL；不直接影响订单/仓位 | 合理。正式授权只到 LGBM v11.1 trader-specific 与 RL observation 对应字段，不得直接接 PositionSizing/订单 |
| MarketEnv 日级事实 | `index_daily`、本地指数事实、MarketEnv registry/模型 | `probability_distribution`、`confidence`、`market_env_probability_top1/top2_margin/entropy/missing_flag` 与 raw index facts；旧 `environment/risk_level/suggested_cap_factor` 只能按证据/诊断读 | TradingPlan 证据、LGBM/RL 正式 raw/probability 输入、regime similarity、验证读板、shadow 权重策略 | 概率与 raw facts 影响正式输入；低置信或概率过平时不得改变正式交易行为 | 基本合理，但口径要修正：5 个概率字段当前工程上是同一概率向量，业务上应按“方向轴 + 波动轴 + 置信轴”组合读；正式行为仍走 `market_env_behavior_gate`，五轴候选只读诊断 |
| INDEX_MINUTE_30M 指数 30 分钟 facts-only | `trad_data/unified/raw/index/minute_30m/{symbol}_minute_30m.csv`，固定 4 指数，metadata 覆盖诊断 | `index_minute_30m_read`、`index_minute_30m_validation_read`，含尾盘收益、午后收益、日内回撤、收盘位置等只读事实 | MarketEnv 风险事实、validation report、人工复核 | 第一阶段不影响正式交易 | 合理。已复用统一下载链路和统一 raw/metadata；禁止接入 TradingPlan 行为、PositionSizing、Team Gate、RL observation/reward/action、模型 latest/history/manifest |
| market_breadth_daily | `stock_daily` 全市场涨跌分布、`market_env_daily_facts`、`ths_daily` | `breadth / down_breadth / net_breadth / health_state / market_state_crosscheck` | TradingPlan brief、weekly_governance、market_env_validation、PositionSizing overlay | 只在特定 PositionSizing overlay 中影响仓位；多数为只读 | 基本合理。必须继续保持 facts-only 和失败不清空上一版 |
| sector_resonance_daily | `ths_daily`、`ths_index`、`ths_member`，通过 `SectorFeatureProvider` 聚合 | `sector_heat_resonance_score / sector_breadth_ratio / sector_concentration_hhi` | 持仓续航/止盈节奏 shadow、研究诊断、后续候选分析 | 当前不影响正式交易 | 合理但原文遗漏。必须标明 `formal_use_allowed=false`，不得替代 SectorEnv 或接入正式订单/仓位/RL/selector registry |
| stock_pool / candidate_generation | 原始行情、基础股票池、MarketEnv、可交易性约束 | `candidate_symbols_by_trader / candidate_scores_by_trader / diagnostics` | stock_selection | 影响候选池，间接影响正式选股 | 合理。候选分不能绕过 selector 直接进交易计划 |
| stock_selection / LGBM serving | 原始行情、fundamental、share_capital、fina_indicator PIT、stock_basic、sector、stock_behavior、market_env、structure_intent 两个正式字段、selector registry | `stock_selection_by_trader / selected_symbols / scores / diagnostics / stock_selector_version_id` | TradingPlan、offline_eval、context_hub、promotion | 直接影响正式选股 | 合理。当前正式 current 以 registry + factor matrix 为准，不以 README 描述或单个 manifest 猜测 |
| structure_intent_fullscope | `stock_daily`、候选窗口、结构评分逻辑 | 正式只输出给 LGBM 的 `structure_pullback_quality / structure_distribution_risk_score`；其他 `structure_intent_*` 为 research-only | LGBM、style_fit、ICIR、研究读板 | 仅两个字段影响正式 selector | 合理。必须禁止其他结构标签回流 TradingPolicy、PositionSizing、RL、订单 |
| style_fit / held_action / shadow 研究层 | stock_selection、structure_intent、交易计划历史、持仓样本 | research-only 解释、候选证据、shadow 分数 | UI、review、人工研究、后续候选方案 | 当前不直接影响正式交易 | 合理但需持续标注 `formal_use_allowed=false` |
| TradingPlan 生成 | stock_selection、MarketEnv、账户/持仓、TradingPolicy、RL serving、本地 OHLCV、可交易性、PositionSizing 证据 | `signals / orders / diagnostics / plan_inputs`；核心字段含 `target_position / current_position / delta_target_position / owner_trader / seat_id` | UI、offline_eval、accounting、signals export、review | 直接影响正式计划 | 合理。它是多源汇合点，字段语义必须最严格 |
| TradingPolicy | stock_selection 分数、市场事实、账户/现金、正式 policy 配置、显式传入的 paper/replay override、只读 shadow 建议、持仓续航/止盈节奏证据 | `policy_entry_score / policy_original_target_position / policy_adjusted_target_position / policy_applied` 等 | PositionSizing、TradingPlan diagnostics | 影响买入预算和目标仓位前置口径 | 基本合理。正式 default/team 默认只读 `config/system/trading_policy_config.json`，不自动读取 `runtime_data/paper_active/trading_policy_config.json`；paper_active 只允许 paper/replay 显式 override 或正式采纳后回写配置。`market_fact_shadow_advice` 是 facts-only；持仓续航正式读法已收口为 `continuation_policy_v1`，旧 `continuation_shadow_v1` 仅兼容保留 |
| PositionSizing | TradingPlan 初始信号、`policy_original_target_position / target_position`、volatility、本地行情、score calibration、position posterior、mode policy、MarketEnv cap、market_breadth overlay | `final_target_position`；在 enforce 时回写 `target_position`；诊断输出 `posterior_scale / posterior_shrink / bayes_edge / volatility_annualized / reasons` | RebalanceScheduler、orders、UI、offline_eval | 直接影响仓位 | 合理但高风险。`posterior_scale / posterior_shrink` 是 sizing 诊断和缩放结果，不是 RL 输入，禁止回灌 RL |
| RebalanceScheduler | `current_position`、上游有效 `final_target_position/target_position`、`local_urgency_before_rebalance_scheduler`、执行节奏配置 | `desired_delta_position / scheduled_delta_today / scheduled_target_today / target_position_source` | order builder、diagnostics、UI | 直接影响当日执行节奏 | 合理。只能拆分上游目标，不得自行发明交易意图 |
| OrderBuilder / signals export | sized/scheduled signals、价格、现金、A股一手/T+1/停牌/涨跌停约束 | `orders[*].symbol/action/quantity/price/value/owner_trader/seat_id/policy_scope`、daily_signals | UI、人工执行、offline_eval 回放 | 直接影响可执行计划 | 合理。orders 是执行预览/展示，不应成为回放唯一 SSOT；回放优先读计划 signals |
| offline_eval | 历史 `reports/trader_plans`、本地行情 SSOT、成本配置、账户 epoch | `results / baselines / plan_coverage_ratio / missing_days / cost metrics` | calibration、posterior、promotion、weekly_governance、evolution monitor | 影响治理和后续参数，不直接下单 | 合理。禁止触网补数，缺本地行情必须显式记录或 fail-fast |
| score_return_calibration | offline_eval history、score fields、horizons、bucket config | `bucket_edges / expected_net_return_* / ready_for_governed_enforce / samples_by_horizon` | PositionSizing、ExitPolicy、weekly_governance | 间接影响仓位/退出策略 | 合理。样本不足时不能 silent enforce |
| position_sizing_posterior | offline_eval history、trader weights、Bayes 配置 | `trader_credibility_summary / posterior_scale / rebalance_evidence_thresholds / ready_for_governed_enforce` | PositionSizing、mode policy、weekly_governance | 间接影响仓位 | 合理。只服务 sizing/downstream，不得成为 RL reward/observation/label |
| RL training / serving | 本地 OHLCV、stock_behavior、sector、CYQ、market_env raw facts、trading plan/eval 证据、incumbent registry | serving 信号中的 `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders` 及 `rl_manifest_path / rl_artifact_id` | TradingPlan、PositionSizing、RebalanceScheduler、治理读板 | 影响学习意图和计划 | 合理。当前正式 observation 为 `d1_observation_v10_3_raw_env_sector_facts`；旧 `trader_intended_target_position / urgency` 不得作为正式 fallback |
| context_hub / review 汇总 | offline_eval、promotion、brief、weekly review、stock_selection、runtime latest | 面向 UI/AI 的索引和摘要 | UI、AI 读板、人工审核 | 不直接影响交易 | 合理。只能汇总，不得反向改 selector/订单/仓位 |
| Mongo / Redis 查询索引 | context_hub 文件、trad_data 文件、只读摘要 | `context_hub_asset_index / trad_data_asset_index / short TTL readout cache` | UI/诊断查询 | 不影响正式交易 | 合理但必须降权：文件仍是 SSOT，Mongo/Redis 是可重建查询索引，不是事实源 |

## 1B. 当前端到端依赖链

每日正式主链：

`raw data download` → `market_env_daily_facts + market_breadth_daily + sector_resonance_daily(best-effort)` → `stock_pool` → `stock_selection` → `trader_plan_export / TradingPlan` → `trading_plan_brief + D1D2 evidence check + daily_signals`。

指数 30 分钟只读验证链：

`INDEX_MINUTE_30M raw + metadata` → `market_index_risk_facts_service.index_minute_30m_read` → `validation_report_service.index_minute_30m_validation_read` → 人工/报告验证。该链不进入正式 TradingPlan 行为、仓位、订单、RL incumbent 或模型 active profile。

周度/周期治理链：

`stock_behavior prepare` → `LGBM weekly training / selector registry` → `trading_plan_offline_eval` → `score_return_calibration + position_sizing_posterior + promotion_evidence + context_hub + weekly_governance`。

核心边界：

- 原始行情、财务、板块数据只以 `trad_data/unified/raw` 为正式事实源。
- 交易计划字段以 `reports/trader_plans` 与 `TradingPlanArtifact.validate_minimal()` 为主契约。
- selector current 以 `runtime_data/stock_selector_registry__global.json::current` 和 `runtime_data/stock_selector_factor_matrix.json.current_production` 为准。
- RL 正式 observation 以 `share/contracts/model_version_contracts.py::RL_OBSERVATION_SCHEMA_VERSION_FORMAL` 为准。
- UI、ContextHub、Mongo、Redis 都只能读或索引，不得变成第二套正式主链。

## 1C. 核心模块依赖合理性评估

这一节回答“模块们用了哪些数据，是否合理，是否需要调整”。结论先行：当前主链方向基本合理，最需要后续盯住的是 **TradingPlan 聚合过重、PositionSizing/RebalanceScheduler 字段语义、selector current 新鲜度、RL 输出边界、market/sector facts 研究字段回流**。

| 模块 | 当前依赖是否合理 | 主要依据 | 主要风险 | 建议动作 |
|---|---|---|---|---|
| `TradingPlan` | 基本合理，但它是全系统最重的汇合点 | 输入来自 stock_selection、MarketEnv、accounting、TradingPolicy、RL serving、PositionSizing 证据；输出 signals/orders/diagnostics | 依赖面太宽，任何字段语义漂移都会放大到计划、评估和 UI；`orders` 容易被误读成回放 SSOT | 保持它是“汇合与落盘层”，不要再塞新事实源；新增字段必须先标明生产者、语义、消费者和是否影响行为 |
| `PositionSizing + RebalanceScheduler` | 合理，但属于最高风险仓位边界 | PositionSizing 形成 `final_target_position/target_position`；RebalanceScheduler 只把有效目标拆成 `scheduled_delta_today/scheduled_target_today` | `local_intended_target_position_before_position_sizing`、`final_target_position`、`scheduled_target_today` 容易被混读；posterior 字段可能被错误回灌 RL | 固定读法：学习意图、最终仓位、当日执行三层分开；`posterior_scale/posterior_shrink` 只服务 sizing/downstream |
| `stock_selection / LGBM` | 合理，是当前最清晰的数据消费层之一 | 读取 raw、PIT 财务、stock_behavior、market_env、structure_intent 两个正式字段；current 由 registry/factor matrix 决定 | registry current、README、manifest、历史质量报告可能时间不同步；研究特征可能被误当正式特征 | 一切正式 serving 以 registry current 为准；新增/退役因子必须同步 factor matrix 和质量证据 |
| `RL training / serving` | 方向合理，但必须持续收口边界 | 正式 observation 固定为 `d1_observation_v10_3_raw_env_sector_facts`；对外学习字段是 `local_*` 三件套 | 旧 `trader_intended_target_position/urgency` 回流；把 PositionSizing 后验或订单结果喂回 RL；candidate schema 被误晋级 | 继续禁止 legacy fallback；candidate observation/动作空间必须通过 registry/manifest/质量门禁后再谈正式 |
| `MarketEnv / INDEX_MINUTE_30M / market_breadth / sector_resonance` | 分层合理，但正式/只读/研究边界必须写死 | MarketEnv probability/raw facts 是正式市场事实；INDEX_MINUTE_30M 是指数 30 分钟 facts-only/validation 且已纳入日更数据集合；market_breadth 是 facts-only crosscheck，少量 overlay 可受控读 history；sector_resonance 是 research-only facts | 低置信状态标签硬控仓位；分钟 facts 被误当交易信号；sector_resonance 被误接 selector/RL/仓位；UI 读板把颜色/状态当门禁 | MarketEnv 概率和 raw facts 分读，低置信/概率过平统一 no-op；INDEX_MINUTE_30M 只做风险事实和验证报告；sector_resonance 保持 `formal_use_allowed=false`；UI 只能展示或解释 |

模块级调整优先级：

1. **先稳 TradingPlan 字段语义**：它是后续所有评估、UI、治理的共同入口。只要这里混字段，下游都会跟着错。
2. **再审 PositionSizing/RebalanceScheduler**：这是资金和仓位边界，任何自动调整都必须可解释、可回退、可离线验证。
3. **再看 stock_selection/LGBM 数据使用**：重点不是“再加数据”，而是确认正式因子是否真的改善前排票和后续计划表现。
4. **RL 只做边界内优化**：先确保 observation/action/serving 字段不越权，再谈学习能力提升。
5. **Market/sector/minute facts 继续保守接线**：先当事实和解释，不直接当交易油门。

当前不建议调整的地方：

- 不建议新增第二套行情、板块或市场环境事实源。
- 不建议把 `INDEX_MINUTE_30M` 接入正式交易计划、仓位、订单、Team Gate、RL observation/reward/action 或模型 active profile；它当前只服务 facts-only 和 validation。
- 不建议让 `context_hub / review / UI / Mongo / Redis` 反向驱动正式交易。
- 不建议把 `sector_resonance_daily`、`style_fit`、`held_action_score` 等 research-only 结果直接接入订单、仓位、RL 或 selector registry。
- 不建议删除旧字段或历史产物，除非完成逐文件消费者审计。

## 1D. TradingPlan 专项：字段语义与数据依赖瘦身评估

本节只回答 TradingPlan 作为“多模块数据汇合层”到底读什么、产什么、谁消费、哪些字段该保留或澄清。结论先行：**当前 TradingPlan 字段不能直接瘦身删除，最优动作是先把字段语义分层写清楚，再做 UI/消费者读法收口**。

### 1D.1 TradingPlan 当前输入输出边界

| 分组 | 主要输入 / 输出字段 | 生产者 | 消费者 | 当前判断 |
|---|---|---|---|---|
| `plan_metadata` | `as_of_date / trader_type / generator_id`，以及市场、selector、RL runtime 相关引用 | `trading_plan_generation` | 契约校验、UI、offline_eval、人工复盘 | 必须保留。它是计划身份和复现实验的最小锚点 |
| `plan_inputs` | 账户、席位、持仓、stock_selection 快照、配置和运行上下文 | `trading_plan_generation` 的输入收集层 | 契约校验、复盘、问题定位 | 保留但降权理解。它是复现和审计输入，不是业务信号，也不应被 UI 当成正式交易建议 |
| `signals` | `symbol / target_position / confidence / selection_score / team_score / owner_trader / seat_id / decision_source / policy_entry_score / current_position / delta_target_position`，以及 RL `local_*` 学习意图字段 | TradingPolicy、RL serving、PositionSizing、席位/账户约束合流后形成 | offline_eval、policy_tuning、UI、daily_signals、review | 必须保留。它是计划回放和评估的主证据，不是简单 UI 列表 |
| `trading_plan.orders` | `symbol / action / action_type / quantity / price / value / owner_trader / seat_id / policy_scope` | OrderBuilder | UI、人工执行、accounting/paper 事件、复盘 | 必须保留。它是当日执行预览/执行计划，但不应被误认为唯一回测 SSOT |
| `diagnostics.trading_policy` | `pre_policy_signals / policy_original_target_position / policy_adjusted_target_position / policy_applied / market_fact_shadow_advice / continuation_policy_v1 / continuation_shadow_v1` | TradingPolicy | offline_eval/tuning、UI、治理读板 | 必须保留。它解释 policy 前后仓位变化；`market_fact_shadow_advice` 是只读建议，`continuation_policy_v1` 参与 strong-only 止盈减速，旧 `continuation_shadow_v1` 仅兼容保留 |
| `diagnostics.position_sizing` | `base_target_position / final_target_position / posterior_scale / posterior_shrink / bayes_edge / volatility_annualized / reasons` | PositionSizing | OrderBuilder、UI、offline_eval、weekly_governance | 必须保留，且属于高风险仓位边界。`posterior_scale/posterior_shrink` 是 sizing 结果和诊断，不是 RL 输入 |
| `diagnostics.rebalance_scheduler` | `current_position / final_target_position / target_position_source / local_urgency_before_rebalance_scheduler / desired_delta_position / scheduled_delta_today / scheduled_target_today / blocked_reasons / notes` | RebalanceScheduler | OrderBuilder、UI、契约校验、复盘 | 必须保留，且属于高风险执行节奏边界。它只能拆分上游目标，不能发明交易意图 |
| `diagnostics.market_env` | 概率分布、置信度、Top1/Top2 margin、raw market facts、market_breadth crosscheck；旧状态/risk/cap 只能作为证据快照 | MarketEnv / market_breadth 合流 | TradingPlan、PositionSizing overlay、UI、offline_eval/tuning | 保留。raw facts 与概率可作为正式证据；低置信或概率过平的语义标签不能变成硬交易门禁 |
| UI/readout 派生字段 | `raw_target_position / formal_target_position` 等展示口径 | `zui` view model / renderer | 人工查看 | 只做展示，不应回写 TradingPlan，也不应成为训练、评估或正式交易输入 |

### 1D.2 TradingPlan 当前代码级接线图（2026-05-22 复核）

本节只看当前代码实际接线，不再扩写全项目数据清单。结论：`TradingPlan` 是当前项目最重的“多源汇合点”，它应该继续承担汇合和落盘职责，但不应该再新增事实源；所有输入都必须能说清“谁生产、谁消费、是否影响正式交易”。

| 接线位置 | 当前代码来源 | 输入/输出含义 | 下游消费者 | 边界判断 |
|---|---|---|---|---|
| 调度入口 | `scheduler_trader_plan_export._collect_plan_files()` 调用 `generate_trading_plan_for_date()` | 传入 `as_of_date / trader_types / account_config / output_dir / plan_inputs / prefer_governed_output` | `reports/trader_plans/<date>/trading_plan_*.json` | 合理。scheduler 是正式入口；不得新增第二条正式计划生成入口 |
| `plan_inputs.default.candidate_pool.stock_selection_snapshot_paths` | scheduler、compare/replay 服务或手工任务 metadata | 定位本次计划实际使用的 stock selection snapshot；不是交易信号本身 | snapshot context、metadata、diagnostics、复盘 | 必须保留。消费者不得只按“同日期 latest 文件”猜测真实输入 |
| `plan_inputs.default.portfolio_context.seat_state_snapshot` | `trading_plan_generation_service_generate_plan_inputs.py` 从 account/seat/budget 诊断派生 | 席位现金、持仓、可买力、锁仓/可卖事实 | Team signals、OrderBuilder、契约校验、UI | 合理。facts-only/read-only；不能被解释成买卖建议 |
| `account_config` | scheduler 优先从本地 paper/accounting SSOT 派生 | 账户现金、持仓、成本、风险输入 | portfolio snapshot、seat state snapshot、risk hard limits、orders | 高风险输入。缺失时正式 scheduler 应 fail-fast，避免默认 100000 误导仓位 |
| `stock_selection snapshot` | `runtime_data/stock_selection_history/*_stock_selection_by_trader.json` | `stock_selection_by_trader / selected_symbols / scores / selector metadata / universe_exclusions` | default team plan、per-trader plan、metadata、diagnostics | 正式候选输入。候选分不能绕过 TradingPlan/Policy/Sizing 直接变订单 |
| `MarketEnv evidence` | `_try_get_market_env_evidence()` 与 market env daily facts | 概率分布、置信度、Top1/Top2 margin、raw index facts、风险证据快照 | trader suggestions、generation limits、TradingPolicy、PositionSizing diagnostics | 合理。raw facts 与概率事实可读；低置信或概率过平时，状态标签、cap 建议和权重建议必须 no-op 或 shadow |
| `policy override / effective config` | 显式参数；paper/replay 显式传入的 paper_active policy override；正式 default/team 默认只读 git 跟踪的正式配置 | 当日 max orders、exposure cap、apply mode 等有效配置 | TradingPlan、PositionSizing、orders、diagnostics | 合理但敏感。override 会改变运行口径，必须在 diagnostics/metadata 留痕；`runtime_data/paper_active/trading_policy_config.json` 不得被正式 default/team 隐式消费，正式采纳必须回写 `config/system/trading_policy_config.json` |
| 本地 OHLCV / data manager | unified raw 本地行情，通过 runtime 依赖读取 | freshness、volatility、stop-loss closes、preflight exclusions | local preflight、TradingPolicy、PositionSizing、诊断 | 合理。禁止触网补数；缺口要显式记录或 fail-fast |
| RL/trader signals | trader RL serving、team coordinator、per-trader signal builder | `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / decision_source / rl_*` | TradingPolicy、PositionSizing、RebalanceScheduler、contract validation、UI | 高风险主链输入。学习意图字段不能和最终仓位字段混读 |
| TradingPolicy | 计划生成过程中对 default/team signals 应用 | `policy_entry_score / policy_original_target_position / policy_adjusted_target_position / policy_applied` | PositionSizing、diagnostics、offline_eval | 合理。它是前置交易政策，不是最终订单层 |
| PositionSizing | signals + volatility + posterior + market regime + score calibration | `final_target_position / target_position / posterior_scale / posterior_shrink / bayes_edge / reasons` | RebalanceScheduler、orders、UI、offline_eval | 最高风险仓位边界。posterior/sizing 字段不得回灌 RL |
| RebalanceScheduler / OrderBuilder | sized signals、当前持仓、价格、A 股一手与风险限制 | `scheduled_delta_today / scheduled_target_today / orders[*]` | scheduler summary、人工执行、paper/accounting、offline_eval | 合理。orders 是执行预览/计划输出，不是上游信号唯一 SSOT |
| `full_plan` 落盘 | `generate_trading_plan_for_date()` | `plan_metadata / trading_plan / signals / trader_evidence / trade_gate / diagnostics / governance / plan_inputs` | UI、offline_eval、review、paper/accounting、promotion、context_hub | 正式计划契约。字段新增/改语义必须同步契约和消费者 |
| governed / held experiment artifact | 同一生成链路的可选附加计划 | governed 计划或 held_add 实验计划 | offline_eval、promotion/research、review | 不得误接正式账户。只有 canonical default 计划能驱动官方 paper/account 链 |

当前代码级判断：

- `TradingPlan` 当前不是单一策略模块，而是“选股、市场、账户、RL、政策、仓位、订单”的汇合层。
- `plan_inputs` 是复现/审计输入，不是业务信号；`signals` 是决策信号；`orders` 是执行层输出；`diagnostics` 是解释层。
- `runtime` 依赖清单只是在整理“生成函数调用哪些能力”，不是新增数据源，也不是新增交易链路。
- 当前最应该守住的边界：不要让 UI、ContextHub、review、Mongo/Redis、research-only 结果反向驱动 `signals / target_position / orders`。

### 1D.3 最容易混读的三层仓位语义

TradingPlan 里最危险的不是字段太多，而是不同阶段的“目标仓位”被当成同一个东西读：

| 层级 | 字段 | 人话解释 | 是否能驱动正式行为 |
|---|---|---|---|
| 学习意图层 | `local_intended_target_position_before_position_sizing`、`local_urgency_before_rebalance_scheduler`、`local_action_intent_before_h3_team_gate_orders` | RL/学习模块在仓位裁剪和分批执行前给出的本地意图 | 不能单独驱动订单。必须经过 policy、sizing、scheduler、风险约束 |
| 最终目标层 | `target_position`、`final_target_position`、`delta_target_position` | policy/sizing 后用于计划和评估的有效仓位目标；不同诊断节点里的 `final_target_position` 表示该节点处理后的目标 | 可以驱动后续计划，但必须看所在阶段和来源 |
| 当日执行层 | `scheduled_delta_today`、`scheduled_target_today`、orders `quantity/value/action` | RebalanceScheduler 和 OrderBuilder 把有效目标转成今天实际走多少 | 可以影响当日执行；但 scheduler 只能分批，不能生成新的买卖理由 |

因此后续文档、UI 和评估读法应统一为：

- `signals.target_position`：计划信号层的正式/有效目标仓位主读口；当日实际执行节奏另看 `rebalance_scheduler` 和 `orders`。
- `local_intended_target_position_before_position_sizing`：学习意图，不是正式目标。
- `policy_original_target_position`：policy 处理前的原始目标。
- `policy_adjusted_target_position`：policy 处理后的目标。
- `diagnostics.position_sizing.final_target_position`：sizing 后目标。
- `diagnostics.rebalance_scheduler.final_target_position`：scheduler 接收到的上游有效目标。
- `diagnostics.rebalance_scheduler.scheduled_target_today`：今天分批后准备执行到的位置。
- `orders[*]`：按价格、现金、手数、T+1、停牌/涨跌停等约束换算后的执行预览。

### 1D.4 当前消费者依赖关系

| 消费者 | 主要读取 | 合理性 | 风险点 | 建议 |
|---|---|---|---|---|
| `offline_eval / policy_tuning` | `reports/trader_plans/<date>/trading_plan_default.json`；优先读 `diagnostics.trading_policy.pre_policy_signals`，否则读 `signals`；同时读 `diagnostics.market_env` | 合理。评估需要计划前后证据，不能只看 orders | 若把 orders 当唯一 SSOT，会丢掉未成交/未执行但有决策意义的目标 | 继续以 `signals` 为回放主证据，orders 只做执行层证据 |
| `UI trading_plan_page` | `signals / trading_plan.orders / plan_metadata / diagnostics`；展示 `raw_target_position/formal_target_position` | 合理。UI 应展示多阶段解释 | `local_intended...` 在部分展示里可能被看成“目标仓位” | UI 文案应区分“学习意图仓位”和“正式目标仓位” |
| `accounting / paper` | README 口径为正式 `trading_plan_default.json` 驱动官方 paper/account 事件 | 合理。正式账户只认 default 主计划 | per-trader、governed、replay/compare 计划误接正式账户会造成脑裂 | 继续禁止 per-trader/replay/compare 计划写官方账本 |
| `daily_signals / review / context_hub` | `signals`、诊断摘要、market/selector/account 证据 | 合理。它们是读板和索引消费者 | 索引/读板被误当 SSOT 或反向影响交易 | 保持只读，不允许反向驱动 TradingPlan |
| 契约校验 | `TradingPlanArtifact.validate_minimal()` 校验 metadata、orders、signals、seat/action、RL learning、rebalance_scheduler 等最小字段 | 合理。当前字段多但有契约锚点 | 贸然删字段会破坏校验和隐性消费者 | 删除前必须逐消费者审计，不能按“看起来重复”删除 |

### 1D.5 瘦身结论

当前不建议做字段删除型瘦身，原因是：

1. `signals` 同时服务计划、评估、调参、UI 和复盘，是主证据层，不能删。
2. `orders` 服务当日执行和 paper/accounting，但不是评估唯一入口，不能用它替代 `signals`。
3. `diagnostics.position_sizing` 和 `diagnostics.rebalance_scheduler` 是仓位和执行节奏的解释链，属于高风险边界，不能删成黑箱。
4. `plan_inputs` 虽然不应作为业务信号，但对复现、排查和契约校验仍有价值。
5. UI 派生字段不是 TradingPlan 的正式输入输出，不应为“文档更清爽”而反向改计划结构。

推荐的瘦身动作是“读法瘦身”而不是“字段瘦身”：

- 短期：在文档和 UI 标签里固定三层仓位语义，避免把学习意图、最终目标、当日执行混成一个“目标仓位”。
- 中期：对 `signals / diagnostics.position_sizing / diagnostics.rebalance_scheduler / diagnostics.trading_policy` 做逐消费者审计，确认哪些字段只有展示价值、哪些字段影响评估或账户。
- 长期：只在确认无正式消费者后，才考虑压缩重复诊断快照；压缩前必须保留 migration/回滚路径。

明确不建议：

- 不建议把 `orders` 改成 offline_eval 唯一输入。
- 不建议把 UI readout 字段写回 TradingPlan。
- 不建议让 `diagnostics.market_env` 的低置信语义标签直接硬控仓位。
- 不建议移除 `signals.target_position`、`owner_trader`、`seat_id`、`decision_source`、`policy_entry_score`、`current_position`、`delta_target_position` 等核心字段。
- 不建议把 `posterior_scale/posterior_shrink`、`scheduled_delta_today`、`scheduled_target_today` 回灌为 RL observation/reward/label。

### 1D.6 反向驱动风险审计（2026-05-22）

本节只回答一个问题：`UI / review / ContextHub / readout / research-only / shadow` 字段有没有反向驱动正式 `signals / target_position / orders`。结论：**UI、review、ContextHub、team verify 读板未发现反向写回正式交易计划；但部分带 shadow/read-only 名称的代码路径本身已经处在 TradingPlan 正式主链内，必须按“受控行为边界”管理，不能简单按展示字段理解。**

| 风险源 | 当前代码证据 | 是否反向驱动正式 `signals/target_position/orders` | 结论 / 处理建议 |
|---|---|---|---|
| UI `raw_target_position / formal_target_position` | `zui/pages/trading_plan_page_modules/trading_plan_page_view_models.py::_build_trader_raw_plan_compare_view()` 从 `signals` 派生只读对照行 | 否 | UI 只读展示，没有发现写回 TradingPlan；继续禁止把 UI 展示字段作为训练、评估或交易输入 |
| ContextHub / review / cloud review | `context_hub_manifest_service.py` 明确 `read_only=True` 且红线写明只是资料目录；`cloud_review_reasoning_service.py` 校验 `read_only_must_be_true` | 否 | 当前是资料索引和归因读板，不是正式事实源；不得反向改 selector、仓位、订单、latest 或 manifest |
| team signals verify / business readout | `trading_plan_generation_service_team_signals_verify.py` 文件职责和输出均标 `facts_only=True` | 否 | 只读验收摘要，不改变 team/default 融合语义；可以服务人工判断，不可直接驱动正式行为 |
| TradingPolicy `market_fact_shadow_advice` | `trading_policy_service.py::_build_market_fact_shadow_advice()` 标 `facts_only=True / used_for_behavior=False / no_behavior_change=True` | 否 | 该 advice 本身不改仓位；文档和 UI 应继续按诊断证据读取 |
| TradingPolicy `continuation_policy_v1` / legacy `continuation_shadow_v1` | `_build_continuation_policy_v1()` 顶层标 `used_for_behavior=true / formal_use_allowed=true / formal_use_scope=strong_confirmed_continuation_take_profit_slowdown_only`；旧 `continuation_shadow_v1` 作为兼容别名保留 | 是，影响 policy 后 `target_position` | 已修正命名债务：正式读法是 `continuation_policy_v1`，只允许 strong-only 止盈减速；不得扩成加仓、覆盖显式卖出、止损、risk hard limits、RL 或 selector |
| PositionSizing / ExitPolicy apply mode | `position_sizing.apply_mode_requested=enforce` 时回写 `target_position`；`exit_policy.apply_mode_effective=enforce` 时 `signals = signals2` | 是，但属于正式仓位/退出主链 | 合理，不属于反向驱动。风险是 UI/文档要说清 shadow/enforce：`shadow` 只诊断，`enforce` 才允许改信号 |
| RL `rl_serving_readonly_candidate_shadow_field` 默认值 | `TradingPlanGenerationConfig.rl_serving_readonly_candidate_shadow_field = "off"`，配置只允许 `off / selection_scores_raw / effective_scores / effective_scores_rank_based / ranked_symbols` | 默认否 | 默认不生效；显式开启后必须按具体值判断，不能被字段名里的 `readonly` 误导 |
| RL `effective_scores_rank_based` | 代码在显式开启时调用 `_apply_effective_scores_rank_based_formal_wiring()`，契约限定只改 `confidence / raw_strength / effective_selection_score`，不得改 `target_position / action_hint / orders` | 有受控影响，但不应影响目标仓位和订单 | 属于强弱解释字段接线，不是订单/仓位放权；继续保留 fixture diff 和保护字段测试 |
| RL `ranked_symbols` | 代码和测试显示显式开启后 `ranked_symbols` 会由 `effective_scores -> selection_scores_raw -> symbol` 重新排序，并以 `formal_owner_handoff_applied` 留痕；测试保护 `target_position / action_hint / signal_action / seat_action_mode / policy_entry_score / signal_strength` 不变 | 有受控输入顺序影响 | 已按当前代码事实对齐 `PROJECT_CONTRACTS.md`：默认关闭；显式 `ranked_symbols` 只允许候选顺序 owner handoff，不删除字段、不改订单/仓位和受保护 signal 字段 |
| governed / held experiment artifact | 生成链路存在可选附加计划，但文档已限定只有 canonical default 计划能驱动官方 paper/account 链 | 否，前提是不误接正式账户 | 继续禁止 replay/compare/per-trader/governed 实验计划写官方账本 |

本轮结论：

1. 未发现 UI、ContextHub、review、cloud review、team verify 这些外部读板模块把只读字段反向写回正式 `signals / target_position / orders`。
2. 真正需要关注的不是“读板反向写回”，而是正式主链内部的命名边界：持仓续航已收口为 `continuation_policy_v1`，旧 `continuation_shadow_v1` 仅兼容保留；`rl_serving_readonly_candidate_shadow_field=ranked_symbols` 名字像只读，但代码和测试显示会做候选顺序 owner handoff。
3. 因此 `fix-data-1` 的 TradingPlan 100 分范围内，应把这些字段列为“高关注受控行为边界”，而不是简单归为 research-only 展示字段。

## 1E. PositionSizing + RebalanceScheduler 专项：仓位字段与执行节奏边界

本节下钻 TradingPlan 中最高风险的资金/仓位边界。结论先行：**PositionSizing 和 RebalanceScheduler 当前依赖方向总体合理，但字段必须按“意图、目标、执行”三层读；不建议删除字段，建议把正式行为字段、诊断字段、候选/影子字段写死边界**。

### 1E.1 当前正式配置与实际链路

当前配置证据来自 `config/config.json`：

| 模块 | 当前配置 | 是否影响正式计划 | 解释 |
|---|---|---|---|
| `position_sizing` | `mode_requested=market_regime_position_overlay_v1`，`apply_mode_requested=enforce` | 是 | 当前默认会在证据满足时按市场状态 cap 调整 `target_position`；若证据缺失/不满足，会写 `diagnostics.position_sizing` 并显式降级 |
| `rebalance_scheduler` | `mode_requested=learning_intent_successor_v1`，`apply_mode_requested=enforce` | 是 | 当前默认会按学习意图 urgency 拆分当日执行节奏；若缺字段、非 team/default 或约束不满足，会 shadow/no-op 并写原因 |

当前主链读法：

`TradingPolicy 后信号` → `PositionSizing` 形成有效目标仓位 → `ExitPolicy` 可能继续做卖出/减仓证据处理 → `OrderBuilder` 在订单转换前调用 `RebalanceScheduler` → `orders`。

这里要注意：PositionSizing 和 RebalanceScheduler 都可能在 `enforce` 时改写信号里的 `target_position`，但含义不同：

- PositionSizing 改的是“有效目标仓位”。
- RebalanceScheduler 改的是“今天计划执行到的阶段目标”。
- OrderBuilder 最后再按价格、现金、手数、T+1、停牌、涨跌停、硬风控等约束生成 orders。

### 1E.2 PositionSizing 输入输出边界

| 数据 / 字段 | 来源 | 用途 | 是否正式行为字段 | 主要风险 | 建议 |
|---|---|---|---|---|---|
| `target_position` | TradingPolicy 后的 signals | PositionSizing 的 baseline；enforce 时可被回写为 sizing 后目标 | 是 | 和学习意图、scheduler 阶段目标混读 | 保留。文档/UI 必须标明所在阶段 |
| `policy_original_target_position / policy_adjusted_target_position` | TradingPolicy | 判断 policy 前后目标差异，给 learning intent guard 做参考 | 是/诊断兼具 | 把 policy 前目标误当最终目标 | 保留。只用于解释和 guard，不单独下单 |
| `local_intended_target_position_before_position_sizing` | RL/学习意图输出 | `learning_intent_successor_v1` 模式下的候选目标来源 | 条件行为字段 | 直接绕过 policy/sizing 风控 | 只能在 guard 允许时使用；缺失或被拦截必须显式降级 |
| `score_return_calibration_last.json` | score-return calibration | Bayes/Kelly 的分桶收益证据 | 间接影响 | 样本不足仍强推 Bayes | 只在 ready 且窗口不过期时用；否则降级 |
| `position_sizing_posterior_last.json` | posterior 服务 | `posterior_scale / posterior_shrink` 的来源 | 间接影响 | 被回灌 RL 或当作交易信号 | 只能服务 sizing/downstream 解释，禁止成为 RL observation/reward/label |
| `position_sizing_mode_policy_last.json` | weekly governance / policy service | `auto` 模式选择依据 | 间接影响 | 未来数据、过期 policy、not ready policy 误驱动仓位 | 保持 fail-closed：未来/过期/not ready 都回落 `kelly_cap_only` |
| 本地 volatility / stock_daily / market_breadth / market index facts | 本地 raw/runtime facts | cap、overlay、市场状态仓位上限 | 是/诊断兼具 | 缺本地证据时 silent fallback | 缺失必须写 `insufficient_*` 或 degradation，不得静默生效 |
| `market_regime_position_cap_4_state*` | MarketEnv raw index facts 派生 | 当前 `market_regime_position_overlay_v1` 的市场状态 cap | 是 | 低置信语义标签直接控仓 | 只读 raw facts/cap 证据，不把低置信标签当硬门禁 |
| `final_target_position` | PositionSizing per_symbol 诊断 | sizing 后目标 | 诊断/解释字段；enforce 后对应 signals `target_position` | 下游把 diagnostics 字段当新输入源 | 保留解释，不新增近义字段 |
| `posterior_scale / posterior_shrink / bucket_shrink / bayes_edge` | Bayes/Kelly 诊断 | 解释为什么放大/缩小或为何未生效 | 诊断字段 | 当成模型训练目标或交易意图 | 保留但降权：不是 RL 输入，不是 selector 特征，不是订单原因本身 |

### 1E.3 RebalanceScheduler 输入输出边界

| 数据 / 字段 | 来源 | 用途 | 是否正式行为字段 | 主要风险 | 建议 |
|---|---|---|---|---|---|
| `current_position` | OrderBuilder 根据持仓股数和最新价格估算 | 计算还差多少仓位 | 是 | 持仓口径错误会导致当日执行节奏错误 | 保留，必须继续来源于账户/持仓/价格事实 |
| `final_target_position` | RebalanceScheduler 接收到的上游 `target_position` | 表示上游已批准目标，不是 scheduler 自己生成的目标 | 是 | 被误读为 scheduler 发明的买卖意图 | 文档固定为“上游有效目标” |
| `desired_delta_position` | `final_target_position - current_position` | 目标缺口 | 是/诊断兼具 | 被当作 RL urgency 或 reward | 保留；只能用于执行节奏和解释 |
| `local_urgency_before_rebalance_scheduler` | 学习意图或静态 urgency fallback | 决定今天推进比例 | 是 | urgency 直接改变目标方向 | 只能影响节奏，不能改变最终目标方向 |
| `scheduled_delta_today` | RebalanceScheduler | 今天推进多少仓位差 | 是 | 被回灌 RL 或误当成目标仓位 | 保留。只表示当日推进量 |
| `scheduled_target_today` | RebalanceScheduler | 今天执行后希望到达的位置 | 是 | 被误当长期目标、训练标签或 selector 特征 | 保留。只表示当日阶段目标 |
| `target_position_source` | RebalanceScheduler 诊断 | 解释本地/学习意图读板来源；不代表 scheduler 自己生成 `final_target_position` | 诊断字段 | 把 source 当行为开关或目标来源 | 保留用于审计，不做新门禁；真正执行目标仍看上游 `final_target_position` |
| `blocked_reasons / degradation_events / reason` | RebalanceScheduler 诊断 | 解释 enforce 为什么没生效或降级 | 诊断字段 | 只看 status 不看原因 | UI/复盘必须一起展示 status 和 reason |

当前代码边界明确写着：`learning_intent_successor_v1` 在 RebalanceScheduler 只消费 successor urgency，目标仓位必须来自上游 PositionSizing 的有效结果。这条边界必须保留，否则执行层会绕过仓位护栏，形成第二套交易意图。

### 1E.4 下游消费者与合理性

| 下游 | 读取内容 | 当前合理性 | 风险 | 建议 |
|---|---|---|---|---|
| `OrderBuilder` | PositionSizing 后 signals；RebalanceScheduler enforce 后 scheduled signals；最后转 orders | 合理 | 把分批目标误认为最终目标；未显式卖出却自动卖旧仓 | 继续保持：scheduler 只拆分，卖出必须来自显式卖出/减仓目标 |
| `TradingPlanArtifact.validate_minimal()` | `diagnostics.rebalance_scheduler` 的稳定字段；signals learning/seat/action 字段 | 合理 | 删除字段会破坏契约 | 不做删除型瘦身 |
| `UI trading_plan_page` | `diagnostics.position_sizing`、`diagnostics.rebalance_scheduler`、`final_target_position`、`scheduled_delta_today` 等 | 合理 | 页面把多个目标仓位叫同一个名字 | UI 标签应固定为“sizing 后目标 / 今日阶段目标 / 今日推进量” |
| `weekly_governance_review` | position sizing compare、mode policy、auto review | 合理 | 把 compare 结果当作自动接管正式配置 | 保持 policy service 的 `result_usage_scope=position_sizing_mode_auto_policy_only` |
| `offline compare / check_position_sizing_auto_once` | 生成隔离计划、比较不同 mode/apply 的影响 | 合理 | plan_root/out_root 指到正式计划或账本 | 继续保留正式根护栏，不把诊断输出写进正式主链 |
| `RL / learning intent` | 对外只给 `local_*` 三件套；候选/影子样本禁止读 downstream 决策 | 合理但高风险 | 用 `scheduled_target_today / desired_delta_position / orders / positions` 训练回自己 | 继续禁止 downstream 字段进入 observation/reward/action/label |

### 1E.5 完整性与准确性结论

在“模块间数据输入输出依赖”的范围内，PositionSizing + RebalanceScheduler 当前可视为已补到 100 分，原因是：

1. 已明确上游：TradingPolicy 后信号、RL local intent、账户/持仓/价格、本地 raw facts、calibration、posterior、mode policy、MarketEnv raw facts。
2. 已明确输出：`target_position/final_target_position`、Bayes/market regime 诊断、`desired_delta_position/scheduled_delta_today/scheduled_target_today`、degradation events。
3. 已明确消费者：OrderBuilder、TradingPlan 契约、UI、offline compare、weekly governance、RL/learning intent 读板。
4. 已明确边界：PositionSizing 可以形成有效目标；RebalanceScheduler 只能把目标拆成当日节奏；两者都不能把 downstream 结果回灌为学习输入。

当前不建议调整：

- 不建议删除 `diagnostics.position_sizing.per_symbol` 或 `diagnostics.rebalance_scheduler.per_symbol`，因为它们已经是解释仓位和执行节奏的核心证据。
- 不建议新增 `effective_target_position / executable_target_position / final_final_target` 这类近义字段，容易加剧混读。
- 不建议把 `scheduled_target_today` 写回长期评估口径；长期评估仍应看 plan signals 的正式目标和对应执行证据。
- 不建议把 Bayes/Kelly、market regime、learning intent successor 三条逻辑合并成一个黑箱字段。
- 不建议为了 UI 好看隐藏 `degradation_events`，因为这正是防 silent fallback 的关键证据。

本节后续动作状态：

1. UI 标签收口已执行：交易计划页应按“学习意图仓位 / sizing 后目标 / 今日阶段目标 / orders 执行结果”读，不再把多阶段字段都叫成同一个“目标仓位”。
2. `stock_selection / LGBM` 专项见下一节 `1F`：正式 selector 以 registry/factor matrix current 为准，research-only 字段不得绕过 current registry。

## 1F. stock_selection / LGBM 专项：正式特征、current registry 与 research-only 边界

本节专门回答 `stock_selection / LGBM` 模块到底读哪些数据、产出什么给下游、哪些特征当前已进入正式 current、哪些字段只能停留在研究/解释层。结论先行：**当前正式选股主链以 `stock_selector_registry__global.json::current` 和 `stock_selector_factor_matrix.json.current_production` 为准；README/contract 里的历史意图、单个 manifest 或旧质量报告都不能单独替代 current。**

### 1F.1 当前正式锚点

| 锚点 | 当前值 | 作用 | 判断 |
|---|---|---|---|
| `design_version` | `stock_selection_lgbm_fix_lgbm_2_v1` | LGBM 训练/推理设计版本 | 正式 |
| `feature_set_version` | `stock_selection_features_v11_1_energy_profile_trader_specific` | 当前特征主线 | 正式 |
| `label_family_version` | `label_v7` | 当前标签族 | 正式 |
| `training_profile_id` | `stock_selection_lgbm_profile_18m_td84_msw_soft_v1` | 18m 训练窗口、时间衰减、市场状态软加权配置 | 正式 |
| registry current | `runtime_data/stock_selector_registry__global.json::current` | serving 采用的 selector 版本 | 正式 SSOT；具体 `version_id/updated_at` 每次 adopt 会变，不写入主表 |
| factor matrix current_production | `runtime_data/stock_selector_factor_matrix.json.current_production` | 共享底座 + trader 覆盖矩阵 | 正式 SSOT；具体版本看运行产物 |
| stock_selection 快照 | `runtime_data/stock_selection_history/*_stock_selection_by_trader.json`，`snapshot_schema_version=v2` | TradingPlan / offline_eval / context_hub 的选股输入 | 正式样本；具体日期和选择结果看对应快照 |
| style_fit supervised shadow | `style_fit_source_mode=supervised`，`style_fit_shadow_status=supervised_shadow_trained` | LGBM 分数旁路解释/小权重融合证据 | 只按 registry 记录使用，不能读作独立正式 selector |

### 1F.2 模块 IO 边界

| 方向 | 数据 / 字段 | 生产者 | 消费者 | 是否影响正式交易 | 边界 |
|---|---|---|---|---|---|
| 输入 | `stock_daily` 的 `open/high/low/close/volume/amount`、复权/停牌/涨跌停等可交易事实 | 统一 raw 数据层 | LGBM feature builder / serving | 是，影响候选特征和可交易性 | 只能读本地 `trad_data/unified/raw`，不得触网补数 |
| 输入 | `fundamental / share_capital / fina_indicator PIT / stock_basic` | raw 数据层 + PIT provider | LGBM feature builder | 是，影响估值、财务、行业等特征 | 财务必须按 PIT 口径，不能用未来季报补历史样本 |
| 输入 | `sector / moneyflow / ths_index / ths_member` 聚合字段 | SectorFeatureProvider 等 | LGBM feature builder | 是，影响板块与资金流特征 | 只读正式 provider 输出；`sector_resonance_daily` 仍是 research-only，不是 selector current 输入 |
| 输入 | `stock_behavior` 基础股性、热度、energy profile 字段 | stock_behavior 派生层 | LGBM v11.1 | 是，当前 current 已读部分字段 | 字段能否生效看 current scope，不按字段名天然授权给订单/仓位/RL |
| 输入 | `market_env_daily_facts` 概率、波动、趋势、缺失标记 | MarketEnv 日级事实 | LGBM feature builder / TradingPlan | 是，影响选股和后续计划证据 | raw facts 与状态标签分读；低置信标签不能硬改仓位 |
| 输入 | `structure_pullback_quality / structure_distribution_risk_score` | `structure_intent_fullscope` | LGBM v11.1 | 是，仅这两个结构字段 | 其他 `structure_intent_*` 仍为 research-only |
| 输入 | selector registry / factor matrix / model paths | selector adopt / factor governance | stock_selection serving、TradingPlan metadata | 是 | current 以 registry + factor matrix 为准，缺版本不得 silent fallback |
| 输出 | `stock_selection_by_trader`、`selected_symbols`、`scores`、`selection_count`、`selection_mode` | stock_selection serving | TradingPlan、offline_eval、context_hub、promotion evidence | 是，直接影响计划候选 | 下游只消费选股结果和分数，不应反向修改 selector registry |
| 输出 | `stock_selector_version_id / feature_set_version / feature_scope_by_trader / diagnostics.feature_cols` | stock_selection serving | TradingPlan metadata、评估、读板 | 是，影响可追溯性 | 这些是审计锚点，不是新交易信号 |
| 输出 | `score_lgbm_raw / score_lgbm_percentile / score_up_prob / score_downside_risk / score_style_fit / score_style_fit_source` | LGBM + style_fit 读板 | TradingPlan、UI、review | 间接影响解释和排序 | style_fit 只能按 registry 记录的小权重/解释使用，不得绕过 LGBM 成为独立下单依据 |

### 1F.3 当前 per-trader feature scope 实际状态

| trader | 当前 scope | 当前 label | 当前特征事实 | 备注 |
|---|---|---|---|---|
| `stable` | `shared_scope_all_traders` | `label_v7_industry_neutral_stable_compounding_quality_floor_v1_h12` | 当前 registry/factor matrix 下通常按 shared scope 读取 heat 与 energy 字段；具体列数看快照 `diagnostics.feature_cols` | 当前是 targeted adopt 后的新口径，不是旧 stable rerank override |
| `trend` | `shared_scope_all_traders` | `label_v7_trend_retention_v2_h10` | 当前 registry/factor matrix 下通常按 shared scope 读取 heat 与 energy 字段；具体列数看快照 `diagnostics.feature_cols` | 当前继承共享 scope，不是单独排除 heat 的 scope |
| `opportunistic` | `opportunistic_v11_1_structure_plus_energy_v1` | `label_v7_industry_neutral_asymmetric_offense_v2_h5` | 当前 trader-specific scope 保留 energy profile，排除 `relative_strength_20d / volume_ratio_10d`；具体列数看快照 | trader-specific scope |
| `explorer` | `explorer_v11_1_structure_plus_energy_v1` | `label_v7_industry_neutral_structural_repair_v1_h5` | 当前 trader-specific scope 保留 energy profile，排除 `relative_strength_20d / volume_ratio_10d`；具体列数看快照 | trader-specific scope |

需要特别写清楚的准确性修正：

- `share/contracts/model_version_contracts.py` 和 `share/contracts/stock_selection_feature_supply_registry.py` 记录了 v11.1 的 trader-specific 设计意图：结构字段共享，heat 字段偏 stable，energy 字段偏 trend/opportunistic/explorer。
- 但当前 `runtime_data/stock_selector_registry__global.json::current` 与 `runtime_data/stock_selection_history/*` 显示，实际 adopted current 是 `stable/trend` 使用 `shared_scope_all_traders`，而该共享 scope 的 serving 诊断中同时包含 heat 与 energy；`opportunistic/explorer` 使用各自 scope，排除了 heat 但保留 energy。
- 因此本文按“当前实际生效”记录为：**stable/trend 共享 70 列；opportunistic/explorer 个性 68 列**。如果后续要恢复“stable 排除 energy、trend 排除 heat”的设计意图，需要通过 factor matrix / registry adopt 产生新的 current，而不能只改 README 或说明文字。

### 1F.4 正式特征、候选特征与禁止回流字段

| 字段族 | 典型字段 | 当前状态 | 允许消费者 | 禁止事项 |
|---|---|---|---|---|
| v6 基础特征 | `atr_20d / avg_amount_60d / return_* / volatility_20d / pe_ttm / pb / roe / sector_* / market_env_prob_*` 等 | 正式底座 | LGBM selector、评估、只读解释 | 不得用未来财务或未来收益补历史 |
| 正式结构字段 | `structure_pullback_quality / structure_distribution_risk_score` | v11.1 current 正式字段 | LGBM selector、选股解释、研究读板 | 不代表整套 `structure_intent_*` 都可进正式链 |
| heat 字段 | `relative_strength_20d / volume_ratio_10d` | 当前 stable/trend shared scope 生效；opportunistic/explorer current 排除 | LGBM selector、只读解释 | 不得直接接订单、仓位、TradingPolicy、PositionSizing、RebalanceScheduler |
| energy profile 字段 | `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / energy_stall_risk / quiet_pullback_quality` | 当前四个 trader 快照均有 energy；opportunistic/explorer 通过 trader-specific scope 生效，stable/trend 通过 shared scope 生效 | LGBM selector、只读解释 | 不得因为字段来自 stock_behavior 就自动授权给 RL/仓位/订单 |
| style_fit supervised shadow | `score_style_fit / score_style_fit_source` 及 supervised manifest | registry 记录的 shadow/小权重辅助 | LGBM 排序辅助、UI/研究解释 | 不得独立替代 LGBM、不得直接改订单/仓位 |
| research-only 结构/持仓字段 | 其他 `structure_intent_*`、held_action 分数、续航/止盈节奏 shadow | research-only | UI、review、人工研究、候选实验 | 不得进 current registry、orders、PositionSizing、TradingPolicy、RL observation/reward/action/label |
| sector_resonance 字段 | `sector_heat_resonance_score / sector_breadth_ratio / sector_concentration_hhi` | facts-only / research-only | 持仓续航 shadow、只读诊断、后续候选研究 | 不得接 selector current、仓位、订单、RL |

### 1F.5 下游消费者与合理性

| 下游模块 | 读取 stock_selection 的内容 | 合理性 | 风险 | 建议 |
|---|---|---|---|---|
| `trading_plan_generation` | 读取最新快照路径、`stock_selection_by_trader`、`selected_symbols`、scores、selector metadata；写入 `plan_metadata.stock_selection` | 合理，是正式选股到交易计划的主接线 | snapshot version 与 registry current 不一致时误读 | 继续在 plan metadata 留痕 `stock_selector_version_id / feature_set_version / feature_scope_by_trader` |
| `trading_plan_offline_eval` | 历史 stock_selection + trader plans + 本地行情 | 合理，用于评估选股/计划质量 | 缺本地行情时触网补数或静默跳过 | 继续本地 fail-fast / 显式 missing |
| `promotion_evidence / weekly_governance` | selector quality、factor matrix、offline eval 证据 | 合理，用于 adopt 和治理 | 单个盈利门禁否决局部因子迁移；旧实验重复测试 | per-trader factor adopt 必须看 factor matrix 和质量证据 |
| `context_hub / UI / review` | 快照、分数、diagnostics、style_fit/structure 解释 | 合理，只读读板 | 读板解释反向驱动正式订单或仓位 | 保持只读，不写 selector registry，不改 TradingPlan |
| `RL training / serving` | 当前只能把 stock_selection 作为候选/上下文边界的一部分 | 条件合理 | 把 LGBM 分数、style_fit、下游仓位结果当 RL reward/label/observation | RL observation 必须走自身 schema；LGBM 字段不得自动回灌 |

### 1F.6 完整性与准确性结论

在“模块间数据输入输出依赖”的范围内，`stock_selection / LGBM` 当前可视为已补到 100 分，原因是：

1. 已明确正式输入：raw 行情/财务/板块、PIT 财务、stock_behavior、market_env、两个结构字段、registry/factor matrix。
2. 已明确正式输出：按 trader 的选股列表、分数、诊断、selector version、feature scope、manifest/registry 留痕。
3. 已明确 current 实际状态：`stable/trend` 共享 70 列，`opportunistic/explorer` 个性 68 列；正式 current 不按旧 README 简化口径推断。
4. 已明确消费者：TradingPlan、offline_eval、promotion/governance、context_hub/UI/review、RL 边界。
5. 已明确红线：research-only 字段、sector_resonance、held_action、style_fit readout、下游仓位/订单结果都不能绕过 registry/factor matrix 进入正式 selector 或交易行为。

当前不建议调整：

- 不建议只改文档就声称改变 LGBM 正式特征范围；正式范围必须由 registry/factor matrix/current snapshot 证明。
- 不建议把 `sector_resonance_daily` 或其他 `structure_intent_*` 直接加入 current registry。
- 不建议因为 stable/trend 当前共享 scope 含 energy，就把 energy 字段授权给 PositionSizing、RebalanceScheduler、orders 或 RL。
- 不建议新增第二套 selector registry、第二套 factor matrix 或 README-only 的 current 解释。

## 1G. RL training / serving 专项：observation、reward、action 与 TradingPlan 边界

本节专门回答 RL 当前到底读哪些数据、训练什么、serving 输出什么给 TradingPlan、哪些下游字段绝不能回灌 RL。结论先行：**当前正式 RL 主链是 `seat_portfolio_v1 + continuous_target_position + d1_observation_v10_3_raw_env_sector_facts`，正式生产只认 `runtime_data/trader_rl_incumbent_registry.json` 里的 incumbent；对外主读口是 `local_*` 学习意图三件套，不是 orders、PositionSizing 结果或 RebalanceScheduler 结果。**

### 1G.1 当前正式锚点

| 锚点 | 当前值 | 作用 | 判断 |
|---|---|---|---|
| 正式训练入口 | `zservices/training/rl_training_runtime.py` | RL canonical training runtime | 正式 |
| 正式 serving 入口 | `zservices/training/rl_serving_runtime.py` + `trading_plan_generation_service_trader_rl_serving.py` | 读取 incumbent、构造 live observation、输出 per-trader signals | 正式 |
| 当前正式 observation | `d1_observation_v10_3_raw_env_sector_facts` | RL 输入主语义版本 | 正式 |
| 当前正式 reward 默认 | `log_return_net_fee` | 训练收益目标，按对数收益并扣显式费用 | 正式 |
| 当前正式 env | `seat_portfolio_v1` | 多资产席位环境 | 正式 |
| 当前正式 action | `continuous_target_position`，`action_space_projection_mode=target_position_ratio_v1` | 每个 slot 输出连续目标仓位比例 | 正式 |
| 当前 slot 数 | `seat_symbol_count=8` | 每个 trader serving / training 的候选槽位数量 | 正式 |
| 当前冠军注册表 | `runtime_data/trader_rl_incumbent_registry.json`，`updated_at_utc=2026-05-13T05:41:24Z` | 生产 serving 的 incumbent SSOT | 正式 |
| 交易计划配置 | `trader_rl_serving_registry_path=runtime_data/trader_rl_incumbent_registry.json`，`rl_serving_readonly_candidate_shadow_field=off` | TradingPlan 从 RL incumbent serving 取数 | 正式配置 |

当前 registry 复核结果：

| trader | incumbent as_of | observation | feature_count | env/action | 备注 |
|---|---|---|---|---|---|
| `stable` | `2026-05-12` | `d1_observation_v10_3_raw_env_sector_facts` | `597` | `seat_portfolio_v1 / continuous_target_position` | registry ready |
| `trend` | `2026-05-12` | `d1_observation_v10_3_raw_env_sector_facts` | `597` | `seat_portfolio_v1 / continuous_target_position` | registry ready |
| `opportunistic` | `2026-05-08` | `d1_observation_v10_3_raw_env_sector_facts` | `597` | `seat_portfolio_v1 / continuous_target_position` | registry ready |
| `explorer` | `2026-05-12` | `d1_observation_v10_3_raw_env_sector_facts` | `597` | `seat_portfolio_v1 / continuous_target_position` | registry ready |

### 1G.2 RL 模块 IO 边界

| 方向 | 数据 / 字段 | 生产者 | 消费者 | 是否影响正式交易 | 边界 |
|---|---|---|---|---|---|
| 输入 | 本地 OHLCV、候选股票历史窗口、可交易性事实 | unified raw / TradingPlan 本地行情加载 | RL training / serving env | 是 | 只读本地数据；缺数据时显式 `rl_serving_error / fallback_blocked`，不得触网补数 |
| 输入 | `stock_behavior` 5 维及 v10.3 新统计字段 | stock_behavior 派生层 | RL observation | 是 | 只按 RL observation contract 使用；不等于 LGBM 特征自动进 RL |
| 输入 | sector13 主干、CYQ、market_env raw facts | sector/provider、CYQ、MarketEnv facts | RL observation | 是 | 当前 formal 不读 sector_resonance research-only；v10.1/v10.2 仍为 candidate/history |
| 输入 | `stock_selection` 的候选排序、effective scores、ranked symbols | stock_selection / TradingPlan 输入收集 | RL serving 候选上下文 | 是 | 是候选上下文，不是 reward；`selection_scores_raw` 已零行为清理，不能读成 RL 仍拥有强弱解释职责 |
| 输入 | `portfolio_context`、当前持仓、可卖股数、现金、席位预算 | account/TradingPlan plan_inputs | RL live state / serving | 是 | serving 前会收口为最小白名单；只作为当前状态事实，不是下游最终答案 |
| 输入 | incumbent registry、manifest、model artifact、signature | RL training / registry publish | RL serving | 是 | serving 强校验 signature，observation 非 formal 或向量维度不匹配必须阻断 |
| 输出 | `target_position / target_position_ratio_raw / delta_target_position / action_hint / seat_action_mode` | RL serving runtime | TradingPlan per-trader signals | 是，但仍是 pre-sizing 意图层 | `target_position` 是兼容 signal 字段，不是最终资金裁决 |
| 输出 | `local_intended_target_position_before_position_sizing` | RL / learning-intent successor | PositionSizing | 是 | 表示仓位器前学习意图；不得与 `final_target_position` 混读 |
| 输出 | `local_urgency_before_rebalance_scheduler` | RL / learning-intent successor | RebalanceScheduler | 是 | 只影响推进节奏，不能改变上游目标方向 |
| 输出 | `local_action_intent_before_h3_team_gate_orders` | RL / learning-intent successor | H3/Team Gate 前局部动作读法 | 是 | 不是订单动作，orders 仍由后续链路生成 |
| 输出 | `training_run_id / training_manifest_path / rl_manifest_path / rl_artifact_id / rl_signature_summary` | RL serving / manifest | TradingPlan metadata、UI、review、契约校验 | 审计影响 | 只做版本和证据留痕，不是交易信号 |

### 1G.3 Observation / reward / action 当前读法

| 项 | 当前正式读法 | 关键事实 | 禁止误读 |
|---|---|---|---|
| observation | `d1_observation_v10_3_raw_env_sector_facts` | formal profile 开启 sector、CYQ、market_env raw facts、stock_behavior；`feature_count=597` | `d1_observation_v10 / v10_1 / v10_2` 是 candidate/history，不得写正式 registry/current/serving |
| observation contract | `observation_schema_version` 表达主语义；`feature_set_id / observation_contract` 表达具体配方和维度 | serving 用 incumbent signature + manifest contract 强校验 | 不能只改训练默认，不同步 incumbent/serving/manifest |
| reward | `log_return_net_fee` | reward 以组合价值对数收益为主，并在 net fee 模式扣 `broker_min5_v1` 费用估计 | 不得把固定持有期、固定分批节奏、显式仓位建议塞进 step reward |
| reward shaping | `risk_pressure_reward_scale` 是轻量风险响应弱引导；`training_schedule` 默认 `0.30` 且有 cap | 当前 incumbent manifest 里部分旧冠军实际值仍可能是 `0.00`，解释正式产物时看 manifest | 不得把 risk shaping 开成替模型下答案的强规则 |
| turnover / invalid penalty | `training_schedule` 默认：stable `0.00050`、trend `0.00035`、opportunistic `0.00018`、explorer `0.00009`；`invalid_action_penalty=0.001` | 这是新训练默认；当前 incumbent 是否采用看各自 manifest | 不得静默分叉第二套默认值 |
| action | `continuous_target_position` | 每个 slot 输出 `0.00~1.00` 目标比例，再投影到统一 `target_position_ratio` | 不得按旧单票 buy/hold/sell 三按钮解释当前主线 |
| env | `seat_portfolio_v1` | 多资产席位环境，能看现金、持仓、T+1 锁定、可卖股数、风险预算等事实 | 这些事实不替 RL 或外层模块直接下最终订单 |

### 1G.4 Training / registry / serving 发布链

| 阶段 | 输入 | 输出 | 正式消费者 | 边界 |
|---|---|---|---|---|
| schedule | `config/training_schedule.json` per-trader 训练参数 | 训练任务参数 | RL training runtime / scheduler | 只定义训练默认，不等于当前 incumbent 已采用 |
| training runtime | 本地数据、observation contract、reward/action/env 参数、incumbent/challenger 策略 | `runtime_data/training_runs/<run_id>/manifest.json`、模型 artifact、评估摘要 | registry publish、review、governance | 必须留痕 observation、reward、action、env、feature_count |
| quality / evidence gate | eval metrics、cost diagnostics、action diagnostics、release gate | `promotion_decision / compare_score / registry_write_gate` | incumbent registry | 未通过不得写 current |
| incumbent registry | 通过门禁的 champion entry | `runtime_data/trader_rl_incumbent_registry.json` | RL serving、TradingPlan | serving 只认该 registry，不读临时训练结果 |
| serving | incumbent registry + manifest + artifact + live state | per-trader signal rows 和 diagnostics | TradingPlan | observation 非 formal、signature mismatch、manifest 缺失、模型缺失都必须阻断 |
| TradingPlan | RL signals + policy/sizing/scheduler/order chain | `signals / diagnostics / orders` | UI、offline_eval、accounting、review | RL 输出仍要经过 policy、PositionSizing、RebalanceScheduler、OrderBuilder |

### 1G.5 下游消费者与禁止回灌边界

| 下游模块 | 读取 RL 的内容 | 合理性 | 风险 | 建议 |
|---|---|---|---|---|
| `TradingPlan` | RL incumbent serving 输出的 signal fields、`local_*`、manifest/artifact/signature | 合理，是当前正式主接线 | 把 `target_position` 当最终仓位 | UI/文档继续标明 pre-sizing 学习意图 |
| `PositionSizing` | `local_intended_target_position_before_position_sizing`、policy 后目标、账户/行情证据 | 合理 | 把 posterior/sizing 后结果回喂 RL | `posterior_scale / posterior_shrink / final_target_position` 禁止进 RL observation/reward/label |
| `RebalanceScheduler` | `local_urgency_before_rebalance_scheduler` + 上游有效目标 | 合理 | urgency 改变目标方向或把 `scheduled_target_today` 当 RL 标签 | scheduler 只能拆节奏，不能生成新交易意图 |
| `Team Gate / H3` | `local_action_intent_before_h3_team_gate_orders`、held action 共享字段 | 有界合理 | H3/Team Gate 最终裁决回灌 RL | final weight、H3 final decision、orders/positions 禁止回灌 |
| `UI / review / context_hub` | `rl_signature_summary`、learning intent、action diagnostics、readout | 合理，只读 | 把 readout 当发布门禁或交易信号 | 只能解释和索引，不写 registry、不改计划 |
| `offline_eval / promotion` | 计划结果、训练 manifest、eval metrics | 合理 | 用单次收益替代 contract/门禁 | 仍看 formal training -> plan export -> offline_eval -> promotion evidence |

明确禁止回灌 RL 的字段：

- PositionSizing 结果：`final_target_position / posterior_scale / posterior_shrink / capital_scale_hint / ready_for_governed_enforce`。
- RebalanceScheduler 结果：`desired_delta_position / scheduled_delta_today / scheduled_target_today`。
- Order / account 结果：`orders[*] / filled positions / accounting outcome`。
- Team Gate / H3 结果：`team final weight / H3 final decision / formal_holding_decision_override`。
- 研究/解释字段：`sector_resonance_daily`、其他 `structure_intent_*`、held_action_score、style_fit readout、review case pack。

### 1G.6 完整性与准确性结论

在“模块间数据输入输出依赖”的范围内，`RL training / serving` 当前可视为已补到 100 分，原因是：

1. 已明确正式输入：本地 OHLCV、stock_behavior、sector/CYQ、market_env raw facts、stock_selection 候选上下文、portfolio_context、incumbent registry/manifest/artifact。
2. 已明确正式输出：`target_position` 兼容字段、`local_*` 学习意图三件套、RL manifest/artifact/signature 留痕。
3. 已明确训练身份：formal observation、reward、env、action、slot 数、feature_count、registry current。
4. 已明确发布链：schedule 默认 -> training manifest -> quality/evidence gate -> incumbent registry -> serving -> TradingPlan。
5. 已明确红线：downstream 仓位、执行、订单、账户、Team Gate/H3 结果以及 research-only 字段不得成为 RL observation、reward、action_space、training label 或 serving 默认输入。

当前不建议调整：

- 不建议继续新增 RL observation 维度；当前处于 observation freeze，除真实语义修正和契约留痕外，不默认加输入。
- 不建议把 `effective_scores / ranked_symbols` 直接删除；它们仍是共享候选上下文和兼容字段，删除要做消费者审计。
- 不建议把 `risk_pressure_reward_scale`、持仓数量偏好或 turnover penalty 当成第二套交易规则；它们只是训练时的轻量 shaping 或成本约束。
- 不建议用当前文档替代正式训练/晋级证据；真正晋级仍要看 manifest、quality/evidence gate、offline_eval 和 promotion evidence。

## 1H. MarketEnv / index minute / sector facts 专项：正式市场事实、分钟 facts、breadth overlay 与 sector resonance 边界

本节专门回答 MarketEnv、INDEX_MINUTE_30M、market_breadth、SectorEnv、sector_resonance 到底各自产生什么事实、谁能读、哪些字段不能反向进入订单、仓位、RL、selector 或 TradingPolicy。结论先行：**MarketEnv probability daily facts 是正式市场事实；INDEX_MINUTE_30M 是指数 30 分钟 facts-only/validation 数据；market_breadth 是 facts-only 市场广度，默认只读，只有显式候选 overlay 可受控读取 history；sector_resonance_daily 是 research-only 板块连续事实，不是 SectorEnv validation 的替代物，也不是正式交易输入。**

### 1H.1 稳定正式锚点

| 锚点 | 稳定路径 / 口径 | 作用 | 判断 |
|---|---|---|---|
| MarketEnv family | `market_env_kmeans_transformer_v1` | MarketEnv 正式模型语义族 | 正式 |
| MarketEnv active profile | `index_core_v5`；具体 `model_version_id / model_feature_count` 以 active pointer 内容为准 | 当前正式指数特征配方 | 正式；`model_version_contracts.py` 仍保留旧 `MARKET_ENV_FEATURE_PROFILE_VERSION` 常量，但 README 与 active pointer 明确 active profile 是 `index_core_v5` |
| MarketEnv manifest schema | `market_env_training_manifest_v1` | 训练产物留痕契约 | 正式 |
| MarketEnv active pointer | `runtime_data/market_env_daily_facts_last.json` | 正式 active 唯一 pointer | 只记录路径和字段契约；具体日期、run id、model id 每日变化，不写入主表 |
| MarketEnv daily CSV | `runtime_data/market_env_daily_facts/market_env_daily_facts__{index_symbol}__{model_version_id}.csv` | 逐日概率、标签、raw index facts 明细 | 正式事实明细；真实数据从 pointer 的 `files_by_index_symbol.*.path` 读取 |
| INDEX_MINUTE_30M raw | `trad_data/unified/raw/index/minute_30m/{symbol}_minute_30m.csv` | 固定 4 指数 30 分钟历史分钟线 | facts-only/validation；覆盖日期只看 metadata 或状态服务，不写入本文主表 |
| INDEX_MINUTE_30M metadata | `trad_data/unified/metadata/index_minute_30m.meta.json` | 分钟级覆盖诊断 | 记录 `latest_trade_time / bars_per_day_min / bars_per_day_median / time_grid_version`，用于状态展示和缺口识别 |
| SectorEnv calibration | `sector_env_calibration_v1 / sector_summary_features_v1 / sector_env_training_manifest_v1` | SectorEnv 校准与 summary feature 语义 | 正式/校准层；当前 `sector_env_validation_last.json` 为 research-only validation readout |
| market_breadth schema | `market_breadth_daily_v1`，`runtime_data/market_breadth_daily_last.json` + history | 全市场涨跌家数广度与三源 crosscheck | 默认 facts-only；具体日期只看运行产物 |
| sector_resonance schema | `sector_resonance_daily_v1`，`runtime_data/sector_resonance_daily_last.json` + history + manifest | 板块热度、广度、集中度连续事实 | 固定 `research_only=true / facts_only=true / formal_use_allowed=false`；具体日期只看运行产物 |

### 1H.2 模块 IO 边界

| 方向 | 数据 / 字段 | 生产者 | 消费者 | 是否影响正式交易 | 边界 |
|---|---|---|---|---|---|
| 输入 | `index_daily` 指数 OHLCV、成交额、均线/回撤/反弹等 raw index facts | unified raw / MarketEnv training runtime | MarketEnv daily facts、MarketEnv validation、TradingPlan evidence、RL raw env facts | 是 | 只认本地 raw 与 active pointer；不得按“仓库最新模型文件”猜 active |
| 输出 | `probability_distribution`、`confidence`、`market_env_probability_top1/top2_margin/entropy/missing_flag`、raw index facts、`model_version_id` | `market_env_daily_facts` | TradingPlan evidence、LGBM、RL、validation、UI/review | 是，但只限概率事实和 raw facts；语义标签/权重/cap 行为受 gate 约束 | 概率事实可正式消费；旧 `risk_level/volatility_state/trend_direction/suggested_cap_factor` 只能作为证据/诊断读。现有 Top1/Top2 是跨 5 个标签的历史兼容摘要，业务判断应继续拆成方向轴与波动轴 |
| 输出 | `market_env_prob_*`、`market_env_probability_top1/top2_margin/entropy/missing_flag` | MarketEnv daily facts / feature supply registry | LGBM、RL、TradingPlan evidence | 是 | 当前正式概率核心字段；缺失必须显式标记，禁止静默回退旧标签市场。`trend_up/trend_down/neutral` 与 `high_volatility/low_volatility` 不应被理解为同一业务维度的互斥标签 |
| 输出 | `market_env_*_axis_score_candidate` | MarketEnv validation | diagnostic/report | 否 | `diagnostic_only`；不得进入 LGBM、RL、交易、仓位、Team Gate 正式消费者 |
| 输入 | `INDEX_MINUTE_30M` 固定 4 指数 30 分钟 OHLCV、`trade_time`、`vol`、`amount` | unified raw / Tushare `idx_mins` / UnifiedDataDownloadCore | `market_index_risk_facts_service`、`validation_report_service`、状态服务 | 否 | 第一阶段只允许 facts-only/shadow/validation；已加入 `DAILY_UPDATE_DATA_TYPES` 做数据补齐，但自动更新不代表允许进入正式模型或交易消费者 |
| 输出 | `index_minute_30m_read.session_facts.*` | `market_index_risk_facts_service` | validation report、人工复核、只读诊断 | 否 | 缺失/权限/列异常必须映射为 `skipped/missing`；不得填 0，不得影响正式交易计划生成 |
| 输出 | `index_minute_30m_validation_read`、summary 中 `index_minute_30m_validation_status / ready_count / required_count` | `validation_report_service` | MarketEnv validation report、人工判断是否有增量解释 | 否 | 只展示最新事实和最小评估口径；不改变 `feature_contract`，不进入 active model profile |
| 输入/输出 | `stock_daily` 全市场 `pct_chg` -> `breadth / down_breadth / net_breadth / health_state` | `market_breadth_service` | brief、weekly governance、validation、UI/review、候选 sizing overlay history | 默认否；显式候选 overlay 才可受控读 history | latest 文件固定 `claim_boundary=facts_only_no_trading_behavior_change`；不得直接改 orders、positions、cap_factor、arbitration_weights、selector registry、RL |
| 输入/输出 | `market_env_daily_facts + ths_daily + stock_daily` -> `market_state_crosscheck` | `market_breadth_service` | 人工复盘、周治理、MarketEnv validation、stable env shadow | 否 | 只回答指数/板块/个股方向是否打架，不是交易门禁 |
| 输入 | `ths_daily / ths_index / ths_member / moneyflow_*` | unified raw sector 数据 | SectorFeatureProvider、SectorEnv validation、LGBM sector features | 条件影响 LGBM；SectorEnv validation 多为研究/校准 | 依赖 `ths_member` 历史快照时必须保留 member snapshot proxy 边界，不得伪装成完全 PIT 历史 |
| 输出 | `sector_heat_resonance_score / sector_breadth_ratio / sector_concentration_hhi` | `SectorFeatureProvider.build_global_sector_summary_feature_frame()` + `sector_resonance_daily_service` | stable env shadow、持仓续航/止盈节奏 shadow、research-only LGBM candidate、只读诊断 | 否 | `formal_use_allowed=false`；不得替代 `sector_env_validation_last`，不得接正式订单、仓位、TradingPolicy、PositionSizing、selector registry、RL observation/reward/action/label/serving |
| 输出 | `stable_env_shadow_summary_v1` | market_breadth crosscheck + sector_resonance readout | weekly、brief、review、UI | 否 | 只读环境提示；`forbidden_uses` 包含 orders、positions、cap_factor、arbitration_weights、selector_registry、RL |

### 1H.3 字段授权表

| 字段族 | 代表字段 | 正式身份 | 允许消费者 | 禁止误读 |
|---|---|---|---|---|
| MarketEnv 概率核心 | `market_env_prob_high_volatility / low_volatility / trend_up / trend_down / neutral` | 正式事实 | LGBM、RL、TradingPlan evidence、validation | 不等于直接买卖信号；不得绕过低置信 no-op 护栏；业务读法优先拆为方向轴 `trend_up/trend_down/neutral` 和波动轴 `high_volatility/low_volatility` |
| MarketEnv 概率诊断 | `market_env_probability_top1 / top2_margin / entropy / missing_flag` | 正式事实；其中 Top1/Top2 是历史兼容摘要 | LGBM、RL、TradingPlan evidence、validation | 不得把 top1 label 当硬门禁；不得把跨轴 Top1-Top2 差距当成方向轴或波动轴质量的唯一证据；missing 不能静默补旧字段 |
| MarketEnv 语义读法 | `environment / risk_level / trend_direction / volatility_state / suggested_cap_factor` | 证据/诊断，部分受 gate 约束 | TradingPlan diagnostics、可治理 artifact、UI/review | 低置信时不得改变 TradingPolicy 风险档、真实 cap、权重或订单 |
| MarketEnv raw index facts | `market_index_ret_5d / ret_20d / vol_20d / volume_ratio_20d / above_ma20 / drawdown_60d / rally_60d` | 正式 raw facts | RL v10.3、market fact shadow、PositionSizing market regime context | 只能作为事实输入；不得被 UI 颜色或标签升级成硬交易规则 |
| MarketEnv 五轴候选 | `market_env_trend_axis_score_candidate` 等 5 个 | diagnostic-only | MarketEnv validation/readout | 不得进 LGBM/RL/交易/仓位/Team Gate 正式消费者 |
| INDEX_MINUTE_30M session facts | 连续字段 `late_session_return_30m / afternoon_return_30m / intraday_max_drawdown_30m / close_location_30m` 已退役；当前只保留 `continuous_session_facts_status / retired_continuous_fields` | facts-only/validation | MarketEnv 风险事实读板、validation report | 本地历史验证显示普通连续值噪音高、置信不足，禁止重新作为 RL / 交易特征采矿；不得进入 TradingPlan 行为、仓位、订单、RL、selector registry 或模型 latest/history/manifest |
| market_breadth | `breadth / down_breadth / net_breadth / health_state / market_state_crosscheck` | facts-only | brief、weekly、validation、UI/review；显式候选 overlay 可读 history | latest 不得直接改变订单、仓位、真实 cap_factor、仲裁权重、selector registry、RL |
| raw breadth candidate | `market_breadth_ratio / market_breadth_5d_avg / up_count / down_count / missing_flag` | candidate/history raw facts | v10.1 raw breadth candidate、coverage audit、候选消融 | 当前不是正式 RL incumbent observation；不得写 registry/current/serving |
| PositionSizing 市场四档 | `market_regime_position_bucket_4_state / cap_4_state / used_for_behavior` | PositionSizing 受控行为字段 | PositionSizing、RebalanceScheduler、TradingPlan diagnostics | 只能由仓位模块解释；不得回灌 RL observation/reward/label |
| sector_resonance 连续事实 | `sector_heat_resonance_score / sector_breadth_ratio / sector_concentration_hhi` | research-only facts | stable env shadow、研究诊断、候选 LGBM 实验 | 不得作为正式交易信号、仓位输入、selector current、RL 输入或 SectorEnv validation 替代 |

### 1H.3A 市场/板块五轴字段来源与读法

这一段回答“市场环境类、板块类等反应市场情况的数据有哪些，以及五轴数字从哪里来”。结论：**五轴有运行时验证数字，但这些数字每天会随 validation 窗口变化，不应固化在本文主账；本文只记录字段来源、生产者、消费者和禁止回流边界。**

重要口径修正：MarketEnv 当前工程字段仍保留 5 个概率标签，但业务解释不应再按“五选一市场状态”理解。`trend_up / trend_down / neutral` 是方向轴，`high_volatility / low_volatility` 是波动轴；合理读法是组合状态，例如 `trend_down + high_volatility`、`trend_down + low_volatility`、`neutral + high_volatility`。因此后续治理不应只追求跨 5 标签的 Top1-Top2 差距变大，而应分别检查方向轴清晰度、波动轴清晰度和两轴组合的置信稳定性。

当前主要市场/板块数据：

| 数据 | 主要字段 | 当前身份 |
|---|---|---|
| `market_env_daily_facts_last.json` | 概率分布、置信度、Top1/Top2 margin、raw index facts | 正式市场事实 pointer；低置信行为 no-op；Top1/Top2 为现有兼容摘要，组合读法需另看方向轴与波动轴 |
| `market_env_validation_last.json` | 五轴验证、置信度、概率压平、趋势/转折复核 | 只读验证，不是交易输入；具体数字看 no-write / latest validation 输出；其中“概率压平”不得只按跨轴 Top1/Top2 解释 |
| `market_breadth_daily_last.json` | `breadth / down_breadth / net_breadth / health_state / market_state_crosscheck` | 市场广度 facts-only |
| `sector_resonance_daily_last.json` | `sector_heat_resonance_score / sector_breadth_ratio / sector_concentration_hhi` | 板块共振 research-only，`formal_use_allowed=false` |
| `sector_env_validation_last.json` | 板块特征覆盖、calibration、member snapshot proxy 边界、resonance shadow summary | SectorEnv research-only validation |

五轴当前读法：

| 五轴 | 运行时关键指标 | 人话判断 | 当前边界 |
|---|---:|---|---|
| 趋势轴 | `trend_up / trend_down / neutral` 内部清晰度、`semantic_agreement_rate_mean`、多指数分歧率、趋势语义错配样本 | 判断上行、下行、震荡是否和 K 线语义一致 | 只读观察；不得直接进 RL 或交易 |
| 波动轴 | `high_volatility / low_volatility` 内部清晰度、低波吸收错配率、波动标签边界、中波缺口 | 判断低波、中波、高波是否识别准确 | 优先修复候选；仍为 research-only |
| 位置轴 | 回撤/反弹位置、future location bucket spread、跨指数/年度稳定性 | 判断高位、低位、回撤、反弹初期是否有稳定分层 | 只能继续做离线消融和契约评审 |
| 转折轴 | `turn_capture_rate_mean`、漏报数、误报率、转折上下文画像 | 判断变盘/拐点是否能提前或同步识别 | 不可正式放权；只读修复方向 |
| 置信/稳定轴 | 低置信率、校准后低置信率、ECE proxy、同轴 margin、组合状态稳定性、现有跨 5 标签 Top1-Top2 margin | 判断模型是否经常拿不准、是否频繁跳变 | 只读；现有 gate 仍按旧 Top1-Top2 兼容口径保护行为，但后续治理应补同轴/组合读法 |

板块侧五轴补充：

- `sector_resonance_daily` 当前只能回答“板块热度、广度、集中度如何”，不能独立给出正式趋势/波动/位置/转折/置信五轴交易判断。
- `sector_env_validation` 当前是 research-only；虽然特征覆盖完整、calibration ready，但历史板块成分依赖 snapshot proxy，不能伪装成完全 PIT 的正式参考。
- 因此板块数据目前更适合做 MarketEnv 旁证和人工复核，不适合直接接订单、仓位、TradingPolicy、PositionSizing、selector registry 或 RL observation。

### 1H.4 下游消费者与合理性

| 下游模块 | 当前读取 | 合理性 | 风险 | 建议 |
|---|---|---|---|---|
| `TradingPlan` | `market_env_daily_facts_last.json` 指向的 daily facts，写 `diagnostics.market_env`、`plan_metadata.market_env` 和 evidence | 合理，是正式计划读市场事实的主入口 | 低置信标签影响真实 cap 或 Team/default 权重 | 继续依赖 behavior gate；`market_env_weight_policy_mode=shadow` 期间只观察权重建议 |
| `MarketEnv validation report` | `index_minute_30m_validation_read` 和 summary 的 ready/status 字段 | 合理，只读验证指数日内结构是否补充日线信息 | 被误读成已经证明可进正式模型或交易 | 只能作为增量解释力评估入口；正式接入前必须另有样本外/滚动窗口证据、feature profile、manifest 和回退方案 |
| `PositionSizing` | Market regime raw facts/cap、显式 sizing overlay 可读取 market_breadth history | 有界合理，是仓位模块职责 | 把 market_breadth latest 当订单或 Trader 动作源 | 继续只让 sizing 解释仓位缩放；overlay 必须保留 `position_sizing_overlay_not_trader_action_source` 边界 |
| `stock_selection / LGBM` | MarketEnv 概率核心字段；sector_resonance 仅 candidate feature set | 字段接线合理，但业务解释需补两轴审计 | LGBM 把 5 个概率当普通数值特征可接受，但治理报告若按五选一解释，会误判特征质量 | 正式 LGBM 只按 registry/factor matrix 证明；MarketEnv 概率后续要补方向轴/波动轴/组合状态 no-write 影响审计 |
| `RL training / serving` | 正式 v10.3 读 MarketEnv probability/raw index facts；v10.1 raw breadth 是 candidate/history | 字段接线合理，但 observation 解释需补两轴审计 | market_breadth 或 sector_resonance 被误写 incumbent observation；或把跨轴 Top1/Top2 当成 RL 已理解组合市场状态的证据 | 当前 incumbent 只认 `d1_observation_v10_3_raw_env_sector_facts` 和 registry signature；sector_resonance 不得接 observation/reward/action/label/serving；MarketEnv 概率组合读法先做 no-write |
| `TradingPolicy` | `market_fact_shadow_advice*`、`continuation_policy_v1` / legacy `continuation_shadow_v1` 可能读取市场硬事实或 breadth | 有界合理 | 只读建议越权变成正式行为 | `market_fact_shadow_advice*` 保持只读；`continuation_policy_v1` 只允许 strong-only 止盈减速，不得改变正式订单生成、加仓、RL、selector 或 PositionSizing 四档 |
| `weekly / brief / review / UI` | market_breadth crosscheck、stable_env_shadow_summary、sector_resonance readout | 合理，只读解释 | UI 把颜色/状态读成门禁 | 只能展示与索引，不得写 registry、不改计划、不发真钱开关 |

### 1H.5 完整性与准确性结论

在“模块间数据输入输出依赖”的范围内，`MarketEnv / INDEX_MINUTE_30M / sector facts` 的字段来源、消费者和禁止回流边界已基本补齐；但 MarketEnv 概率业务读法发现一处需要继续修订的口径：5 个概率字段不能继续被简单解释成同一业务维度的五选一标签。当前结论改为“字段账基本完整，MarketEnv 概率语义仍需两轴 no-write 复核”，原因是：

1. 已明确正式事实层：MarketEnv active pointer、active profile、daily facts CSV、概率核心字段和 raw index facts。
2. 已明确指数 30 分钟 facts-only 层：`INDEX_MINUTE_30M` 只允许通过统一 raw/metadata 进入 `index_minute_30m_read` 和 validation report，不进入正式交易行为。
3. 已明确只读/候选层：market_breadth latest/history、raw breadth candidate、stable_env_shadow_summary。
4. 已明确研究层：sector_resonance_daily 固定 research-only/facts-only/formal_use_allowed=false，不能替代 SectorEnv validation 或接入正式交易链。
5. 已明确消费者：TradingPlan、PositionSizing、LGBM、RL、TradingPolicy shadow、weekly/brief/review/UI，以及 INDEX_MINUTE_30M 的只读风险事实和 validation report。
6. 已明确红线：INDEX_MINUTE_30M、sector_resonance、MarketEnv 五轴候选、market_breadth latest、stable env shadow 不得直接影响订单、仓位、RL observation/reward/action/label/serving、selector registry、TradingPolicy 或 PositionSizing，除非后续有明确授权、契约、评估和回退。
7. 新增待修订项：MarketEnv validation 与部分报告仍使用 `probability_top1_label / top2_margin / entropy` 的五标签兼容读法；后续应补方向轴、波动轴、组合状态和同轴置信的 no-write 审计，再决定是否调整 validation 读法或消费者解释。

当前不建议调整：

- 不建议把 `sector_resonance_daily` 升级成正式 SectorEnv 或正式交易输入；当前数据仍受 member snapshot proxy 与 research-only 边界约束。
- 不建议把 `INDEX_MINUTE_30M` 升级成正式 MarketEnv active profile、RL observation、TradingPolicy、PositionSizing、Team Gate 或订单输入；当前只完成数据和只读验证闭环。
- 不建议把 `market_breadth_daily_last.json` 的 RED/YELLOW/GREEN 直接接成 cap_factor 或订单门禁；它只能做事实 crosscheck 和只读提示。
- 不建议恢复 MarketEnv 五轴候选字段到 LGBM/RL/交易主链；当前正式表达是概率核心和 raw facts。
- 不建议在完成两轴组合 no-write 审计前继续把 `probability_flatness_penalty_v1` 当作默认下一步；它可能仍沿用跨 5 标签拉大 Top1/Top2 的旧口径。
- 不建议仅凭本文改变 active pointer、incumbent registry、selector registry 或 PositionSizing 默认行为；这些必须由代码契约、评估证据、manifest 与回退方案共同证明。

## 2. 原始采集数据有哪些

### 2.1 统一原始目录

当前统一原始数据根目录是 `trad_data/unified/raw/`。主流目录如下：

- `stock/`
- `index/`
- `sector/`
- `fund/`
- `macro/`
- `dragon_tiger/`
- `news/`

### 2.2 采集型数据总表

| 数据族 | 主要目录/文件 | 来源口径 | 更新频率 | 置信度 | 主要用途 |
|---|---|---|---|---|---|
| `stock_daily` | `trad_data/unified/raw/stock/stock_daily/{daily|symbol}` | 股票日线 | 每日 | 高 | 选股、股性、回测、交易计划、RL、市场广度 |
| `stock_fundamental` | `trad_data/unified/raw/stock/fundamental/{daily|symbol}` | `daily_basic` | 每日 | 高 | 选股特征、财务/估值类特征 |
| `share_capital` | `trad_data/unified/raw/stock/share_capital/{daily|symbol}` | 由 `daily_basic` 派生的股本/市值/估值快照 | 每日 | 高 | 选股、仓位和估值相关特征 |
| `index_daily` | `trad_data/unified/raw/index/daily` | 指数日线 | 每日 | 高 | MarketEnv、市场状态、仓位门控 |
| `index_minute_30m` | `trad_data/unified/raw/index/minute_30m/{symbol}_minute_30m.csv` | Tushare `idx_mins`，固定 4 指数 30 分钟线 | 已纳入既有每日自动更新；仍保持 facts-only/validation | 中高 | MarketEnv 日内结构 facts-only、validation report；不得影响正式交易行为 |
| `ths_daily` | `trad_data/unified/raw/sector/ths_daily/daily` | 同花顺板块日行情 | 每日 | 高 | 板块环境、板块事实、市场状态 |
| `moneyflow_ind_ths` | `trad_data/unified/raw/sector/moneyflow_ind_ths/daily` | 同花顺行业板块资金流 | 每日 | 中高 | 板块资金流特征、市场环境 |
| `moneyflow_cnt_ths` | `trad_data/unified/raw/sector/moneyflow_cnt_ths/daily` | 同花顺概念板块资金流 | 每日 | 中高 | 板块资金流特征、市场环境 |
| `fund_data` | `trad_data/unified/raw/fund/...` | `moneyflow` | 每日 | 中高 | 资金流类特征、诊断 |
| `enhanced_money_flow` | `trad_data/unified/raw/fund/...` | 增强资金流 | 每日 | 中高 | 资金流增强特征 |
| `dragon_tiger_list` | `trad_data/unified/raw/dragon_tiger/...` | 龙虎榜 | 每日 | 中高 | 交易行为诊断、选股辅助 |
| `institutional_flow` | `trad_data/unified/raw/fund/institutional_flow/...` | 大宗交易/机构资金流 | 每日 | 中高 | 资金流/行为诊断 |
| `stk_limit` | `trad_data/unified/raw/stock/stk_limit/daily` | 涨跌停价 | 每日 | 高 | 回测、可交易性检查 |
| `suspend` | `trad_data/unified/raw/stock/suspend/daily` | 停复牌 | 每日 | 高 | 可交易性检查、过滤 |
| `adj_factor` | `trad_data/unified/raw/stock/adj_factor/{daily|symbol}` | 复权因子 | 每日 | 高 | 前复权调整、回测、特征 |
| `margin` | `trad_data/unified/raw/stock/margin/daily` | 融资融券明细 | 每日 | 中 | 目前多为积累/审计 |
| `cyq_perf` | `trad_data/unified/raw/stock/cyq_perf/symbol` | 筹码分布表现 | 每日增量（基础股票池） | 中高 | 股性、结构、LGBM/研究 |
| `stock_basic` | `trad_data/unified/raw/stock/basic` | 股票基础信息 | 月度 | 高 | 股票池、基础元信息 |
| `macro` | `trad_data/unified/raw/macro` | 宏观数据 | 月度 | 中高 | 宏观研究、背景特征 |
| `ths_index` | `trad_data/unified/raw/sector/ths_index` | 同花顺板块列表 | 月度 | 高 | 板块字典、映射 |
| `ths_member` | `trad_data/unified/raw/sector/ths_member` | 板块成分映射 | 月度 | 高 | 板块映射、选股和环境分析 |
| `fina_indicator` | `trad_data/unified/raw/stock/fina_indicator/quarterly` | 季报财务指标 | 季度 | 高 | PIT 特征、选股、财务分析 |
| `news` | `trad_data/unified/raw/news/{company,general,policy}` | 新闻/资讯/政策文本 | 侧边数据，未见统一日更主表 | 中 | 新闻系统、政策分析、辅助认知 |

### 2.3 采集层判断

- `stock_daily / index_daily / ths_daily / moneyflow_* / stk_limit / suspend / adj_factor` 是当前最核心的**日更采集层**。
- `index_minute_30m` 是当前已完成回填和显式维护入口的**只读验证采集层**；它有统一 raw/metadata，但第一阶段不属于每日自动更新主链。
- `stock_basic / macro / ths_index / ths_member` 属于**月更采集层**。
- `fina_indicator` 属于**季更采集层**。
- `news`、`policy` 在目录里能看到，但这次没有看到它们被统一数据目录主表和日更配置完整收口，暂按**侧边数据**看待。

## 3. 派生数据有哪些

### 3.1 统一派生层

派生数据主要落在两类地方：

- `trad_data/unified/derived/...`
- `runtime_data/...`

### 3.2 派生数据总表

| 数据族 | 主要产物 | 生产模块 | 主要消费者 | 置信度 | 更新状态 |
|---|---|---|---|---|---|
| `stock_behavior` | `trad_data/unified/derived/stock_behavior/{daily|manifest}` + `runtime_data/stock_behavior_last.json` | `zservices.data.stock_behavior_runtime` | `zservices.providers.stock_behavior_provider`、LGBM、RL、compare | 高；`stock_behavior_features_v2` 内 5 个 energy profile 字段仅授权 LGBM v11.1 trader-specific 使用与只读解释 | 已接入自动刷新 |
| `structure_intent_fullscope` | `runtime_data/tmp/structure_intent_fullscope/{structure_intent_report_last.json,structure_intent_report_history,structure_intent_manifest_last.json}` | `zservices.preflight.structure_intent_phase1a_probe_service` | LGBM v11.1、TradingPolicy `continuation_policy_v1`、style_fit/ICIR 只读读板 | 高（仅限 v11.1 两个正式结构字段；其余结构读板仍为 research-only） | 已接入 best-effort 自动刷新 |
| `market_env_daily_facts` | `runtime_data/market_env_daily_facts_last.json` + 按日事实文件 | `zservices.market_env.daily_facts_runtime`、scheduler market_env 任务 | `trading_plan_generation`、`RL training`、`regime_similarity`、`validation` | 高 | 持续更新 |
| `index_minute_30m_read` | `market_index_risk_facts_service` 返回结构中的 `index_minute_30m_read` | `zservices.market_env.market_index_risk_facts_service` | `validation_report_service`、只读风险事实读板 | 中高；facts-only，缺失必须 `skipped/missing` | 随调用读取 raw，不写正式交易产物 |
| `index_minute_30m_validation_read` | validation report 中的 `index_minute_30m_validation_read` 与 summary ready/status 字段 | `zservices.market_env.validation_report_service` | MarketEnv validation、人工评估增量解释力 | 中；当前只定义最小评估口径，不宣称正式有效 | 按验证报告生成时刷新 |
| `market_breadth_daily` | `runtime_data/market_breadth_daily_last.json` + history | `zservices.market_env.market_breadth_service` | `market_env_validation`、`trading_plan_brief`、`weekly_governance_review`、`position_sizing` | 高 | 持续更新 |
| `sector_resonance_daily` | `runtime_data/sector_resonance_daily_last.json` + history + manifest | `zservices.sector.sector_resonance_daily_service` | 持仓续航/止盈节奏 shadow、research-only LGBM 候选、只读诊断 | 中高；facts-only/research-only，`formal_use_allowed=false` | 已接入每日 MarketEnv facts refresh 后的 best-effort 刷新 |
| `stock_selection_history` | `runtime_data/stock_selection_history/*_stock_selection_by_trader.json` | stock selection / selector 主链 | `trading_plan_generation`、`offline_eval`、`promotion_evidence`、`context_hub` | 高 | 日更/按调度 |
| `stock_selector_registry__global` | `runtime_data/stock_selector_registry__global.json` | selector adopt / 周训 | `trading_plan_generation`、`offline_eval`、`promotion` | 高 | 持续更新但非日更 |
| `stock_selection_quality*` | quality / weekly rollup / regime slice / factor governance | 选股质量服务 | `promotion_evidence`、`weekly_governance`、`因子治理` | 高 | 周/批次更新 |
| `score_return_calibration` | `runtime_data/score_return_calibration_last.json` | `zservices.trading.score_return_calibration_service` | `position_sizing`、`exit_policy`、`learned_urgency` | 高 | 周期更新 |
| `position_sizing_posterior` | `runtime_data/position_sizing_posterior_last.json` | `zservices.trading.position_sizing_posterior_service` | `position_sizing_mode_policy`、`max_position_size`、`weekly_governance` | 高 | 周期更新 |
| `position_sizing_mode_policy` | `runtime_data/position_sizing_mode_policy_last.json` | `zservices.trading.position_sizing_mode_policy_service` | `trading_plan_generation`、`weekly_governance`、paper-active | 高 | 周期更新 |
| `market_env_trader_weight_policy` | `runtime_data/market_env_trader_weight_policy_last.json` | `zservices.trading.market_env_trader_weight_calibration_service` | `trading_plan_generation`、`weekly_governance` | 高 | 周期更新 |
| `trading_plan_offline_eval` | `runtime_data/trading_plan_offline_eval_last.json` + history | `zservices.trading.trading_plan_offline_evaluation_service` | `promotion_evidence`、`profit_path_diagnostics`、`weekly_governance_review`、`RL evidence` | 高 | 持续更新 |
| `trading_plan_brief` | `runtime_data/trading_plan_brief_last.json` + history | `zservices.preflight.trading_plan_briefing_service` | `UI`、`review_case_pack`、`context_hub` | 高 | 持续更新 |
| `promotion_evidence` | `runtime_data/promotion_evidence_last.json` + history | `zservices.trading.promotion_evidence_service` | `manual_review_ack`、晋升流程、周治理 | 高 | 周期更新 |
| `trading_policy_tuning` | `runtime_data/trading_policy_tuning_last.json` 等 | `zservices.trading.trading_policy_tuning_batch_service` | `position_sizing_mode_policy`、`paper_active`、`weekly_governance` | 中高 | 批量/按需 |
| `trading_policy_chain` | `runtime_data/trading_policy_chain_last.json` | 链路证据服务 | `weekly_review`、`治理` | 中高 | 周期更新 |
| `weekly_governance_review` | `runtime_data/weekly_governance_review_last.json` | `zservices.preflight.weekly_governance_review_service` | `review`、`context_hub`、`读板` | 高 | 周更 |
| `review_case_pack` | `runtime_data/review/review_case_pack_last.json` | `zservices.preflight.review_case_pack_service` | `review`、`UI`、`AI 读板` | 高 | 周期更新 |
| `context_hub` | `runtime_data/context_hub/manifest/context_hub_last.json` 等 | `zservices.preflight.context_hub_manifest_service` | `UI`、`AI 读板`、多入口索引 | 高 | 持续更新 |
| `rl_training_runs` | `runtime_data/training_runs/<run_id>/manifest.json` | RL training runtime | `RL 总览`、`incumbent registry`、训练调度 | 高 | 训练时更新 |
| `trader_rl_incumbent_registry` | `runtime_data/trader_rl_incumbent_registry.json` | RL serving / training | `trading plan`、`RL serving` | 高 | 训练/晋级时更新 |
| `rl_plateau_diagnostics` | `runtime_data/rl_plateau_diagnostics_last.json` | RL plateau 诊断 | `RL 决策`、`治理` | 中高 | 按诊断任务更新 |

### 3.3 研究/影子/只读派生层

这类产物的共同点是：**可以看，但不能默认当正式行为输入**。已参与正式行为的受控证据不放入本表，避免把行为字段误读成只读研究字段。

| 数据族 | 主要产物 | 典型消费者 | 置信度 |
|---|---|---|---|
| `structure_intent` | `runtime_data/tmp/structure_intent_report_last.json`、`manifest_last.json`、`research_readout_last.json` | `StockSelectionInfoPage`、结构研究读板 | 低到中；fullscope 内 `structure_pullback_quality / structure_distribution_risk_score` 已单独晋级为 LGBM v11.1 正式共享特征 |
| `style_fit_shadow` | `runtime_data/tmp/style_fit_shadow_report_last.json` | 选股解释页、研究读板 | 中 |
| `held_action_score` | `runtime_data/tmp/held_action_score_report_last.json`、`held_action_formal_candidate_evidence_last.json` | held 研究、H2/H3 证据链 | 中 |
| `market_fact_shadow_advice*` | `TradingPolicy diagnostics` 中的 shadow 建议 | 只读诊断、研究对比 | 中 |
| `candidate_shadow / replay sandboxes` | `runtime_data/candidate_shadow/*`、`runtime_data/held_action_replay_sandboxes/*` 等 | 回放研究、历史补样本 | 低到中 |
| `production_aligned_replay_*` | 独立回放目录与历史 | 复盘、对照、迁移验证 | 中 |

## 4. 数据置信度怎么分

- **高置信**：
  - 外部源成功下载后的原始快照；
  - 由确定性代码从原始快照直接派生的事实层；
  - 有明确 latest/history/manifest 且消费者稳定的正式 SSOT。
- **中置信**：
  - 需要窗口、假设或校准才能解释的派生层；
  - 周期报告、posterior、calibration、tuning 类结果；
  - 有正式消费者，但不是直接交易裁决。
- **低置信**：
  - shadow / candidate / replay / temporary / research-only 结果；
  - 只允许旁观、解释、对照，不允许直接改正式订单、仓位、RL 主链。

### 4.1 freshness 不进入本文主账

本文不再维护“当前 latest 到哪天”的日常状态表，原因是这些值会随每日下载、派生刷新、周度评估而变化，放在模块交互数据总账里会很快过期，反而误导后续优化。

需要看新鲜度时，按专项入口读取：

| freshness 问题 | 应看哪里 | 本文是否固化日期 |
|---|---|---|
| raw 数据是否补齐 | `trad_data/unified/metadata/*`、raw coverage audit、下载任务报告 | 否 |
| MarketEnv facts 当前到哪天 | `runtime_data/market_env_daily_facts_last.json` | 否 |
| market_breadth / sector_resonance 当前到哪天 | 各自 `*_last.json` 与 history | 否 |
| TradingPlan / offline_eval / weekly_governance 新鲜度 | 各自 latest 的 `as_of/window_end/status` | 否 |
| 某次排查需要证据快照 | 本文附录或专项报告可写“抽样时点”，但必须标明只是一次性证据 | 只作为附录，不进主表 |

## 5. 哪些数据在持续更新

### 5.1 已有明确自动更新口径的

从 `config/data_download_config.py` 和调度器代码看，以下数据是明确纳入自动更新链的：

- **每日更新**：
  - `STOCK`
  - `STOCK_FUNDAMENTAL`
  - `SHARE_CAPITAL`
  - `FUND_DATA`
  - `ENHANCED_MONEY_FLOW`
  - `INDEX_DAILY`
  - `THS_DAILY`
  - `MONEYFLOW_IND_THS`
  - `MONEYFLOW_CNT_THS`
  - `DRAGON_TIGER_LIST`
  - `INSTITUTIONAL_FLOW`
  - `STK_LIMIT`
  - `SUSPEND`
  - `ADJ_FACTOR`
  - `MARGIN`
  - `CYQ_PERF`（当前限定基础股票池增量）
- **专项范围固定、但已纳入既有每日自动更新**：
  - `INDEX_MINUTE_30M`（固定 4 指数，复用现有 `download_single_day(data_types=[DataType.INDEX_MINUTE_30M])` / 统一下载链路；已完成近 3 年回填和状态可见性；自动更新只代表数据补齐，不代表允许进入正式交易行为）
- **月度更新**：
  - `STOCK_BASIC`
  - `MACRO`
  - `THS_INDEX`
  - `THS_MEMBER`
- **季度更新**：
  - `FINA_INDICATOR`

### 5.2 这次看到的“持续更新”结论

- **是持续更新的**：多个关键日级 raw 和派生层已有自动刷新链；具体最新日期不写在本文主账里，按 metadata、latest pointer 和任务报告读取。
- **不是所有数据都日更**：`stock_basic`、`fina_indicator` 这类本来就是月度/季度节奏。
- **指数 30 分钟数据当前已纳入既有日更数据集合，但仍不是正式交易行为主链**：`INDEX_MINUTE_30M` 已加入 `DAILY_UPDATE_DATA_TYPES`，会随既有收盘后数据更新编排补齐；但它仍处于 facts-only/validation 阶段，不得被误读为已进入正式交易计划、仓位、订单或 RL 主链。
- **不是所有派生层都同频更新**：`weekly_governance_review`、`position_sizing_posterior`、`score_return_calibration`、`trading_plan_offline_eval` 这类本来就是周期更新；判断新鲜度时必须看 `as_of/window_end/status`。
- **不是所有侧边数据都已统一自动化**：`news/policy` 这一块目前仍更像侧边系统，不宜直接和正式交易主链等价。

## 6. 哪些模块把这些数据当输入或输出

### 6.0 生产代码扫描结果

本轮对生产 `.py` 文件做了数据路径静态扫描，按模块族得到如下结果：

2026-06-01 增量说明：本次没有重算全项目静态扫描统计，只针对 MarketEnv / market_breadth / sector_resonance / SectorEnv validation / `INDEX_MINUTE_30M` 的字段来源、五轴验证读法和正式/只读边界做定向复核；因此下表的历史文件数仍按 2026-05-22 口径理解。

| 模块族 | 命中生产文件数 | 主要输入 | 主要输出 | 当前判断 |
|---|---:|---|---|---|
| 数据下载/存储 | `10` | `config/data_download_config.py`、`share.types.DataType`、`trad_data/unified/raw/*`、`trad_data/unified/trading_calendar.csv` | `trad_data/unified/raw/*`、`trad_data/unified/metadata/*`、`runtime_data/tmp/trad_data_snapshot_status_last.json` | 正式采集与元数据底座 |
| MarketEnv / SectorEnv | `14` | `index_daily`、`ths_daily`、板块资金流、MarketEnv 模型/registry | `runtime_data/market_env_daily_facts_last.json`、`market_env_validation_last.json`、`market_env_regime_similarity_last.json`、`sector_env_validation_last.json` | 正式/只读市场事实层 |
| Stock Selection / LGBM | `14` | `stock_daily`、`fundamental`、`fina_indicator`、`sector`、`stock_behavior`、`market_env_daily_facts` | `runtime_data/stock_selection_history/*`、`stock_selector_registry__global.json`、`stock_selection_quality*`、`stock_selection_lgbm_ranker/*` | 正式选股与训练主链 |
| TradingPlan / Policy / PositionSizing | `36` | `stock_selection_history`、`reports/trader_plans`、`accounting`、`market_env_daily_facts`、`score_return_calibration`、`position_sizing_posterior`、`paper_active` | `reports/trader_plans/*`、`trading_plan_offline_eval_last.json`、`trading_policy_tuning*`、`position_sizing_mode_policy_last.json` | 正式交易计划、仓位、政策和对照核心 |
| Scheduler jobs | `19` | `task_requests`、`stock_selection_history`、`reports/trader_plans`、各类 latest | 调度任务 metadata、daily signals、offline eval、weekly governance、training runs | 自动更新和任务编排主入口 |
| Preflight / Review / Context | `27` | `offline_eval`、`promotion_evidence`、`stock_selection_quality`、`market_env`、`review`、`tmp shadow` | `context_hub`、`review_case_pack`、`weekly_governance_review`、`raw_snapshot_coverage`、`rootcause` | 只读汇总、证据链、复盘读板 |
| RL training | `10` | `stock_selection`、`market_env_daily_facts`、`sector_env`、`trading_plan_offline_eval_history`、`incumbent registry` | `runtime_data/training_runs/*`、`trader_rl_incumbent_registry.json`、`tmp/rl_training_batch*`、`tmp/rl_reward_regression*` | RL 训练/晋级/进度证据层 |
| UI / ZUI | `17` | `runtime_data/*_last.json`、`reports/trader_plans`、`accounting`、`paper_active`、`tmp active tasks` | 主要是展示；少量页面触发任务 request | 读板和任务触发，不应自行生成第二套结论 |
| 模型备份/资产索引 | `2` | `models/*`、`runtime_data/training_runs`、`stock_selector_registry`、`market_env`、`style_fit/held_action` | 备份包、资产索引 | 运维和恢复辅助 |

静态扫描结论：

- 命中最多的正式主链路径是：
  - `reports/trader_plans`
  - `runtime_data/stock_selection_history`
  - `runtime_data/trading_plan_offline_eval_last.json`
  - `runtime_data/accounting`
  - `runtime_data/score_return_calibration_last.json`
  - `runtime_data/position_sizing_posterior_last.json`
  - `runtime_data/market_env_daily_facts_last.json`
  - `runtime_data/trader_rl_incumbent_registry.json`
- 命中最多的研究/影子路径是：
  - `runtime_data/tmp/*`
  - `reports/*_compare/*`
  - `runtime_data/production_aligned_replay_*`
  - `runtime_data/held_action_replay_sandboxes/*`
- 这些扫描只能证明“代码里有读写候选”，不能自动证明每个分支在当前调度中都会执行。

### 6.1 原始行情/财务/板块数据 → 选股/训练/回测

- `stock_daily`
  - 输入给：
    - `zservices.data.stock_behavior_runtime`
    - `zservices.providers.stock_behavior_provider`
    - `zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service`
    - `zservices.trading.trading_plan_generation_service`
    - `zservices.market_env.market_breadth_service`
    - `zservices.preflight.raw_snapshot_coverage_audit_service`
  - 输出到：
    - `stock_behavior`
    - `market_breadth`
    - 选股特征集、回测、交易计划
- `stock_fundamental / share_capital / fina_indicator / stock_basic`
  - 输入给：
    - LGBM 特征构建
    - PIT 财务特征
    - 选股质量分析
    - 预检/覆盖审计
  - 输出到：
    - `stock_selection` 训练特征
    - 财务/估值因子
- `index_daily`
  - 输入给：
    - `zservices.market_env.daily_facts_runtime`
    - `zservices.market_env.validation_report_service`
    - `zservices.market_env.regime_similarity_service`
    - `zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_market_env`
    - `zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing`
    - `zservices.trading.trading_policy_service`
  - 输出到：
    - `market_env_daily_facts`
    - `market_env_validation`
    - `position_sizing` 风险档和 market regime 证据
- `index_minute_30m`
  - 输入给：
    - `zservices.market_env.market_index_risk_facts_service`
    - `zservices.market_env.validation_report_service`
    - `zservices.data.unified_data_status_service`
    - `zservices.data.data_download_web_service`
  - 输出到：
    - `index_minute_30m_read`
    - `index_minute_30m_validation_read`
    - unified metadata 状态摘要
  - 边界：
    - 第一阶段只读，不进入 TradingPlan 行为、PositionSizing、TradingPolicy、Team Gate、订单、RL observation/reward/action、selector registry 或模型 latest/history/manifest。
- `ths_daily / moneyflow_ind_ths / moneyflow_cnt_ths / ths_index / ths_member`
  - 输入给：
    - `zservices.market_env.sector_env_training_runtime`
    - `zservices.providers.sector_feature_provider`
    - `market_env_validation`
    - `trading_plan_brief`
  - 输出到：
    - 板块环境、板块资金流、板块映射特征
- `fund_data / enhanced_money_flow / dragon_tiger_list / institutional_flow / stk_limit / suspend / adj_factor / margin / cyq_perf`
  - 输入给：
    - `backtest`
    - `feature provider`
    - `preflight`
    - `structure / style_fit / stock behavior` 相关诊断
  - 输出到：
    - 资金流、限制、停复牌、复权、筹码等事实层

### 6.2 派生事实 → 交易计划 / 评估 / 晋升 / 门禁

- `market_env_daily_facts`
  - 输出给：
    - `trading_plan_generation`
    - `market_env_validation`
    - `regime_similarity`
    - `RL training / evaluation`
    - `context_hub`
- `index_minute_30m_read / index_minute_30m_validation_read`
  - 输出给：
    - `validation_report_service`
    - MarketEnv 只读风险事实读板
    - 人工复核与后续增量解释力评估
  - 字段：
    - `continuous_session_facts_status`
    - `retired_continuous_fields`
    - `index_minute_30m_validation_status / ready_count / required_count`
  - 边界：
    - 普通连续 30 分钟事实已因低置信和采矿风险退役；后续只允许另行验证高置信 sparse flag，不能输出买卖建议，不能改变正式计划、仓位、订单、Team Gate、RL 或模型产物。
- `market_breadth_daily`
  - 输出给：
    - `trading_plan_brief`
    - `weekly_governance_review`
    - `market_env_validation`
    - `position_sizing` 的市场宽度辅助事实
  - 边界：
    - 多数消费者只能只读展示或交叉验证；只有已显式治理的 PositionSizing overlay 能读取其 facts，并且必须保留降级原因。
- `sector_resonance_daily`
  - 输出给：
    - 持仓续航 / 止盈节奏 shadow
    - research-only LGBM 候选和只读诊断
    - 后续板块联动分析
  - 字段：
    - `sector_heat_resonance_score`
    - `sector_breadth_ratio`
    - `sector_concentration_hhi`
  - 边界：
    - 当前固定 `research_only=true / facts_only=true / formal_use_allowed=false`。
    - 不得读作 `sector_env_validation_last` 替代物；不得接正式订单、仓位、TradingPolicy、PositionSizing、selector registry、RL observation/reward/action/label/serving。
- `stock_behavior`
  - 输出给：
    - `stock_selection`
    - `LGBM / RL`
    - `compare / preflight / provider`
  - 当前正式字段：
    - `relative_strength_20d`：股票近 20 日相对强弱。LGBM v11 仅给 `stable` 作为个性因子启用；RL observation 已按自身正式 schema 使用。
    - `volume_ratio_10d`：近 10 日量能相对水平。LGBM v11 仅给 `stable` 作为个性因子启用；RL observation 已按自身正式 schema 使用。
  - `stock_behavior_features_v2 / energy_profile_v1` 新增字段：
    - `amount_ratio_10v10`：成交额放大倍数，近 10 日平均成交额相对前 10 日平均成交额。
    - `volume_ratio_10v10`：成交量放大倍数，近 10 日平均成交量相对前 10 日平均成交量。
    - `energy_confirm_uptrend`：放量确认上涨，用于识别“量能与价格趋势同向确认”。
    - `energy_stall_risk`：放量滞涨风险，用于识别“量能放大但价格不跟随”的分歧或派发风险。
    - `quiet_pullback_quality`：缩量回调质量，用于识别“趋势未坏且回调量能收缩”的健康调整。
  - energy 字段当前正式消费者：
    - `stock_selection_features_v11_1_energy_profile_trader_specific` 是当前正式特征主线；实际是否启用到某个 trader 以 registry/factor matrix 的 current scope 为准。
    - `2026-05-21` 复核时，current snapshot 显示 `stable/trend` 的 `shared_scope_all_traders` 同时包含 heat 与 5 个 energy profile 字段；`opportunistic/explorer` 的 trader-specific scope 包含 5 个 energy profile 字段并排除 `relative_strength_20d / volume_ratio_10d`。
  - energy 字段边界：
    - 允许用于 LGBM selector 特征、选股解释、人工关注票复盘、交易计划只读读板。
    - 不直接授权 RL 正式 observation、订单、仓位、Team Gate、TradingPolicy、PositionSizing 或 RebalanceScheduler 正式裁决。
  - 持续更新判断：该数据族已在 `stock_price_update` 后、`trad_data snapshot` 同步前刷新当天文件，周度 LGBM 训练前也会补最近训练窗口缺口；因此不是一次性新数据。
- `structure_intent_fullscope`
  - 输出给：
    - `LGBM v11.1`：正式只消费 `structure_pullback_quality / structure_distribution_risk_score` 两个字段，四个 trader 共享。
    - `trading_policy continuation shadow`：只读持仓续航 / 止盈节奏证据。
    - `style_fit / ICIR / StockSelectionInfoPage`：只读解释与质量读板。
  - 字段边界：
    - `structure_pullback_quality`：高质量回踩评分，帮助 LGBM 识别“调整后仍有结构支撑”的股票。
    - `structure_distribution_risk_score`：派发风险评分，帮助 LGBM 规避高位出货/结构恶化风险。
    - 其他结构标签、风险标记、质量字段仍按研究/只读字段处理，不自动进入订单、仓位、TradingPolicy、PositionSizing 或 RL。
  - 持续更新判断：full-scope 链已挂在正式 4-trader `stock_selection` 快照完成后的 best-effort refresh，固定 `symbol_scope=stock_daily_symbols`，失败不阻断主链、不清空上一版 latest/history/manifest。
- `stock_selector_registry__global` + `stock_selection_history`
  - 输出给：
    - `trading_plan_generation`
    - `trading_plan_offline_eval`
    - `promotion_evidence`
    - `context_hub`
    - `evidence freshness`
  - 当前正式状态：
    - `2026-05-21` 复核时，registry current 指向 `stock_selection_features_v11_1_energy_profile_trader_specific`。
    - `stable`：`shared_scope_all_traders + label_v7_industry_neutral_stable_compounding_quality_floor_v1_h12`。
    - `trend`：`shared_scope_all_traders + label_v7_trend_retention_v2_h10`。
    - `opportunistic / explorer`：维持各自 `*_v11_1_structure_plus_energy_v1` scope。
  - 边界：
    - 正式 current 只以 `runtime_data/stock_selector_registry__global.json::current` 和 `runtime_data/stock_selector_factor_matrix.json.current_production` 为准；旧 stable rerank override 不再作为 current 能力维护。
- `trading_plan_offline_eval`
  - 输出给：
    - `promotion_evidence`
    - `profit_path_diagnostics`
    - `weekly_governance_review`
    - `review_case_pack`
    - `RL Step C/D` 证据
- `score_return_calibration / position_sizing_posterior`
  - 输出给：
    - `position_sizing_mode_policy`
    - `exit_policy`
    - `max_position_size_offline_compare`
    - `weekly_governance_review`
- `market_env_trader_weight_policy`
  - 输出给：
    - `trading_plan_generation`
    - `weekly_governance_review`
    - `team weight apply`
- `trading_policy_tuning / trading_policy_chain`
  - 输出给：
    - `position_sizing_mode_policy`
    - `paper_active/trading_policy_config`
    - `weekly_governance_review`

### 6.3 只读汇总层 → UI / 读板 / 人工审核

- `trading_plan_brief`
- `review_case_pack`
- `context_hub`
- `weekly_governance_review`
- `cognitive_review_smoke` / `market_env_regime_similarity`

这些层的共同点是：

- 主要是**汇总**和**解释**；
- 不能反向改变订单、仓位、RL 输入或 selector registry；
- 适合给人看，也适合给 AI 快速读取上下文。

### 6.4 模块间字段级输入输出主表

这一节是用户真正关心的部分：**模块交互字段**。

| 上游模块 | 下游模块 | 交互字段/结构 | 字段作用 | 当前置信度 |
|---|---|---|---|---|
| 原始行情/财务/板块读取层 | `stock_selection / LGBM / feature builders` | `symbol / ts_code`、`date / trade_date`、`open / high / low / close / volume / amount`、`ann_date / end_date`、`roe / gross_margin / debt_to_assets`、`ts_code / con_code`、`net_amount / net_amount_rate`、`winner_rate / cost_50pct / weight_avg` | 构造选股、风格、资金流、筹码、财务 PIT 特征 | 高：来自数据目录和特征代码 |
| `candidate_generation` | `stock_selection` | 请求：`as_of_date / universe_symbols / trader_types / market_env / max_candidates_by_trader / trace_id`；结果：`base_trade_date / candidate_symbols_by_trader / candidate_scores_by_trader / diagnostics`；候选分：`symbol / score / rank / factors / meta` | 给不同 trader 生成候选池和候选评分 | 高：有 `share/contracts/candidate_generation_contracts.py` |
| `stock_selection` | `trading_plan_generation / offline_eval / context_hub` | 顶层：`as_of_date / stock_selection_by_trader / trace_id / snapshot_schema_version`；每个 trader：`selected_symbols / scores / selection_count / selection_mode / diagnostics`；候选诊断：`symbol / score_final / score_lgbm_raw / score_lgbm_percentile / score_up_prob / score_downside_risk / score_style_fit / score_style_fit_source` | 把“选哪些票、为什么排前面”交给交易计划和后续评估 | 高：样本和代码均确认 |
| `market_env / INDEX_MINUTE_30M / market_breadth / sector_resonance` | `trading_plan_generation / position_sizing / RL evaluation / validation_report / context_hub / research` | 输入 schema：指数日线 `trade_date / close / open / high / low / volume`，可选 `pct_chg / amount / pre_close`；指数 30 分钟 `ts_code / trade_time / open / high / low / close / vol / amount`；板块 `ts_code / trade_date / close / pct_change / vol / turnover_rate`；广度 `breadth / down_breadth / net_breadth`；板块共振 `sector_heat_resonance_score / sector_breadth_ratio / sector_concentration_hhi`；输出：`probability_distribution / confidence / market_env_probability_top1 / market_env_probability_top2_margin / market_env_probability_entropy / market_env_probability_missing_flag / model_version`、raw index facts 与 facts-only crosscheck；旧 `environment / risk_level / suggested_cap_factor` 只按证据/诊断读；分钟连续 facts 已退役，仅输出退役状态与 ready/status | 给交易计划、仓位评估、RL raw/probability observation、只读研究提供市场/板块事实；MarketEnv 概率应按方向轴 + 波动轴 + 置信轴组合解释；INDEX_MINUTE_30M 只给验证报告和风险事实读板 | 高：MarketEnv 概率/raw facts 与 market_breadth；中高：INDEX_MINUTE_30M 与 sector_resonance 仍为 facts-only/research-only；MarketEnv 五轴候选为 diagnostic-only；当前仍需补两轴组合 no-write 审计 |
| `stock_selection + market_env + accounting + RL serving` | `trading_plan_generation` | 输入合流：`selected_symbols / scores`、`market_env.*`、账户/持仓 `current_position / avg_cost / sellable_shares / locked_shares_today / deployable_cash`、RL `training_run_id / training_manifest_path / rl_manifest_path / rl_artifact_id / rl_signature_summary`、学习意图 `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders` | 生成最终信号、订单、诊断 | 高：正式计划样本和契约均确认 |
| `trading_plan_generation` | `trade_gate / UI / offline_eval / accounting` | `plan_metadata.as_of_date / trader_type / generator_id / market_env / stock_selection / rl_runtime`；`signals[*].symbol / target_position / confidence / selection_score / team_score / owner_trader / seat_id / decision_source / policy_entry_score / current_position / delta_target_position`；`trading_plan.orders[*].symbol / action / action_type / quantity / price / value / owner_trader / seat_id / policy_scope` | 模块间最核心“信号与订单”契约 | 高：有 `TradingPlanArtifact.validate_minimal()` 和运行样本 |
| `position_sizing` | `trading_plan_generation / diagnostics / UI` | 输入：`policy_original_target_position / policy_adjusted_target_position / current_position / target_position / volatility evidence / score_return_calibration / position_sizing_posterior / mode_policy / market_regime facts`；输出：`final_target_position / target_position / delta_target_position / posterior_scale / posterior_shrink / bayes_edge / volatility_annualized / market_regime_position_bucket_4_state / market_regime_position_cap_4_state_used_for_behavior / reasons` | 把原始目标仓位裁剪为正式仓位；`posterior_scale / posterior_shrink` 是 sizing 结果/诊断，不是 RL 输入 | 高：正式计划样本和代码确认；注意这是资金/仓位高风险边界 |
| `rebalance_scheduler` | `trading_plan_generation / orders` | 输入：`current_position / final_target_position / local_urgency_before_rebalance_scheduler / desired_delta_position`；输出：`scheduled_delta_today / scheduled_target_today / blocked_reasons / notes / target_position_source` | 把目标仓位拆成当日可执行节奏 | 高：契约校验和样本确认 |
| `team_seat_budget / team_account_exposure` | `trading_plan_generation / risk diagnostics` | `owner_trader / seat_id / deployable_cash / reserved_cash / approved_buying_power / max_gross_exposure / constraints_applied / same_symbol / industry_exposure / theme_exposure / summary` | 控制团队席位、现金、同票/行业暴露 | 中高：样本确认，字段层级较深仍需专项审计 |
| `trading_plan_offline_eval` | `score_return_calibration / position_sizing_posterior / promotion_evidence / weekly_governance` | `window_start / window_end / trader_type / horizon / universe / candidate / candidate_governed / baselines / plan_coverage_ratio / missing_days` | 用历史窗口评估计划质量和仓位后验 | 高：正式评估样本确认 |
| `score_return_calibration` | `position_sizing_mode_policy / exit_policy / weekly_governance` | 输入：`offline_eval_history_dir / plan_root / trader_types / horizons_days / score_fields_* / bucket_edges`；输出：`ready_for_governed_enforce / ready_for_paper_enforce / samples_by_horizon / n_samples_total / results` | 把分数校准为收益证据 | 中高：有 dataclass 与样本 |
| `position_sizing_posterior` | `position_sizing(bayes_kelly)` | 输入：`offline_eval_history_dir / horizons_days / trader_types / min_windows_per_trader / edge_definition / bayes_cfg`；输出：`ready_for_governed_enforce / ready_for_paper_enforce / traders_ready_count / windows_used / governed / paper` | 给 Bayes/Kelly 仓位提供 trader 可信度 | 中高：有 dataclass 与样本 |
| `UI/app` | `scheduler` | 请求外壳：`request_id / request_type / source / requested_at / payload / not_before / payload_hash`；典型 payload：`data_types / download_mode / as_of_date / trader_types / horizons / window_end / mode_a / mode_b / apply_mode` | 跨容器任务交互，不直接表达交易语义 | 高：有 `task_request_inbox.py` |

字段级结论：

- **正式主链字段**主要集中在：`stock_selection_by_trader`、`market_env`、`signals`、`orders`、`diagnostics.position_sizing`、`diagnostics.rebalance_scheduler`、`trading_plan_offline_eval.results`。
- **LGBM v11.1 特征字段**当前已经拆清楚：`structure_pullback_quality / structure_distribution_risk_score` 是正式结构特征；`relative_strength_20d / volume_ratio_10d` 与 5 个 energy profile 字段是否启用到具体 trader，要按 current registry/factor matrix 与快照 `diagnostics.feature_cols` 判断。`2026-05-21` 复核时，stable/trend 共享 70 列且同时含 heat+energy，opportunistic/explorer 个性 68 列且排除 heat、保留 energy。这些字段只授权 LGBM selector 使用和只读解释，不代表自动授权 RL、订单、仓位或交易政策主链。
- **仓位相关字段**是最高风险字段：`target_position / final_target_position / delta_target_position / market_regime_position_cap_4_state / posterior_scale / posterior_shrink / scheduled_delta_today`。
- **RL 学习意图字段**不能和仓位执行结果混读：`local_intended_target_position_before_position_sizing` 表示 position_sizing 前的本地学习意图；`target_position / final_target_position` 才是裁剪后的行为字段。
- **只读解释字段**不能反向接主链：`score_style_fit_source`、`structure_intent_*`、`review_case_pack`、`context_hub` 等字段更偏解释/诊断，不能自动改变订单或仓位。
- **当前正式 RL observation**：以 `RL_OBSERVATION_SCHEMA_VERSION_FORMAL = d1_observation_v10_3_raw_env_sector_facts` 为准；`d1_observation_v10_raw_env_facts / v10_1 / v10_2` 只能按 candidate 或历史对照理解。
- **posterior / sizing 字段边界**：`posterior_scale / posterior_shrink / capital_scale_hint` 只能作为 PositionSizing 或下游发布证据，不得成为 RL observation、reward、training label 或 serving 默认输入。

### 6.5 字段样本定位路径

下面这些路径是这次梳理里最值得优先盯住的“正式或准正式数据锚点”：

| 路径/产物 | 数据性质 | 主要生产者 | 主要消费者 | 置信度 | 备注 |
|---|---|---|---|---|---|
| `reports/trader_plans/` | 正式交易计划根目录 | 交易计划生成、调度导出 | offline eval、position sizing、UI、review、promotion evidence | 高 | 正式主链之一，不能随意改口径 |
| `runtime_data/stock_selection_history/` | 选股历史快照 | stock selection / scheduler | trading plan、offline eval、context_hub、promotion evidence | 高 | 选股结果回溯主入口 |
| `runtime_data/accounting/` | 账户/仓位/资金账本派生事实 | 交易/账本链 | trading plan、评估、UI | 中高 | 是否能删要逐文件确认 |
| `runtime_data/trading_plan_offline_eval_last.json` | 正式评估汇总 | `trading_plan_offline_eval` 任务 | weekly_governance、review_case_pack、promotion evidence | 高 | 评估口径锚点 |
| `runtime_data/score_return_calibration_last.json` | 收益-评分标定结果 | position sizing / calibration | `position_sizing_mode_policy`、weekly_governance | 高 | 影响仓位政策，但不是订单本身 |
| `runtime_data/position_sizing_posterior_last.json` | 仓位后验与解释 | position sizing | `position_sizing_mode_policy`、exit_policy、UI | 高 | 正式仓位决策的重要输入 |
| `runtime_data/market_env_daily_facts_last.json` | 市场环境派生事实 | market_env 服务 | trading plan、regime_similarity、RL eval | 高 | 市场状态共同输入 |
| `trad_data/unified/raw/index/minute_30m/` | 指数 30 分钟 raw SSOT | 统一下载链路 / Tushare `idx_mins` | market_index_risk_facts、validation report、状态摘要 | 中高 | facts-only/validation，不是正式交易输入 |
| `trad_data/unified/metadata/index_minute_30m.meta.json` | 指数 30 分钟覆盖 metadata | UnifiedDataDownloadCore / metadata manager | 状态服务、覆盖诊断、回填计划复核 | 中高 | 记录 latest_trade_time 与 bar 覆盖诊断 |
| `runtime_data/sector_resonance_daily_last.json` | 板块共振日级事实 | sector resonance 服务 | research-only、shadow、只读诊断 | 中高 | facts-only，不是正式交易输入 |
| `runtime_data/trader_rl_incumbent_registry.json` | RL 当前入选产物登记 | RL training / eval | serving、training、governance | 中高 | 版本与产物追踪锚点 |
| `runtime_data/tmp/rl_training_batch_last.json` | 训练批次元数据 | RL 训练准备 | training worker、diagnostics | 中 | 临时/研究性质更强 |
| `runtime_data/tmp/active_training_tasks.json` | 活跃训练任务快照 | scheduler | UI、运维、任务协调 | 中高 | 运行态快照，不是正式事实层 |
| `context_hub_asset_index / trad_data_asset_index` | Mongo 可重建查询索引 | context_hub / trad_data asset index 服务 | UI、诊断查询 | 中 | 文件仍是 SSOT，Mongo 只加速查询和缺口诊断 |

结论：

- 上表只用于定位字段样本和运行时证据，不是本文主结论。
- 真正的主结论以上一节“模块间字段级输入输出主表”为准。
- 真要改字段语义、删除字段或迁移字段，必须沿生产者、修改者、消费者逐项追踪。

## 7. 非本轮范围的专项审计清单与边界

- `news / policy` 子系统：存在，但目前仍是侧边数据；若未来要接正式交易链，需要单独完成“所有输入/输出/消费者”的专项表。
- `runtime_data/tmp/*`：大多是临时、影子、研究或过渡产物，不能默认当正式事实层；字段是否能被正式模块读取，要逐项确认消费者。
- `research / shadow / candidate / replay`：常见于 `runtime_data/tmp`、`candidate_shadow`、`replay sandboxes`、`review`，默认只能当只读证据或实验材料。
- `trad_data/environment_partitions/*`：看起来更像历史分层或实验分区，是否仍在主链中，要逐项看调用方。
- `reports/*_compare/*` 与其他对照结果：多半是诊断/研究产物，不应直接反向接入订单、仓位或 selector registry。
- `margin`：已下载但当前更多是积累/审计用途，正式接入还需要独立证据链。
- `UI 展示字段`：很多字段只是展示或解释，不代表下游正式消费；需要区分“页面读到了”和“交易链使用了”。
- `legacy 字段`：例如旧的仓位三档字段、旧学习意图字段，历史读取可兼容，但不能误认成当前正式入口。

## 8. 已存在的类似文档

- `docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md`：数据分类、目录布局、元数据、缺口治理的母文档。
- `trad_data/unified/raw/DATA_CATALOG.md`：统一原始数据目录 SSOT，最接近“原始数据总表”。
- `docs/howto/add_new_data_type_checklist.md`：新增数据类型接入清单。
- `README.md`：正式入口索引和 runtime SSOT 索引。
- `docs/architecture/PROJECT_CONTRACTS.md`：正式项目契约，定义关键路径的边界和消费者约束。

## 9. 完整性与准确性结论

- 按本轮重新定义的目标：**模块级数据 IO 依赖图**，本文对主要字段来源、生产者、消费者和禁止回流边界已经基本补齐。
- 按字段语义准确性：已补齐 `sector_resonance_daily`、Mongo/Redis 查询索引边界、当前 selector registry/factor matrix、`stock_selection / LGBM` current 实际特征 scope、`RL training / serving` observation/reward/action/registry/serving 边界、正式 RL observation、PositionSizing/RebalanceScheduler 高风险字段语义、`MarketEnv / market_breadth / SectorEnv / sector_resonance` 正式/只读/研究边界；但 MarketEnv 5 个概率字段的业务解释发现新问题：不能继续按“五选一”理解，后续需补方向轴、波动轴、组合状态和同轴置信 no-write 审计。
- 这个结论不代表逐函数 IO 审计、UI 页面字段审计、测试 fixture 审计或文件删除迁移审计已经完成；这些是另一个粒度的专项工作。
- 后续如果要判断“哪些数据不合理、哪些模块依赖过重、哪些可以调整”，建议以 `1A. 模块间数据 IO 总图` 和 `1C. 核心模块依赖合理性评估` 为主入口，再按具体模块下钻代码。

## 9A. 只读抽样核验：两条高风险链路

核验时间：北京时间 **2026-05-21 16:52**。本节只读抽样，不改代码、不改配置、不改 runtime 数据。目的不是证明所有历史样本都正确，而是用最新可见样本验证本文 IO 边界是否能解释真实产物。

### 9A.1 `accounting -> TradingPlan -> PositionSizing -> orders`

抽样来源：

- `runtime_data/accounting/account_snapshot_last.json`：`as_of_date=2026-05-20`，status=`ok`，cash=`100618.6563`，positions 为空对象。
- `runtime_data/accounting/seat_ledger_last.json`：`as_of_date=2026-05-20`，status=`ok`。
- `reports/trader_plans/2026-05-20/trading_plan_default.json`：3 条 signals，3 条 `trading_plan.orders`。

核验结果：

| 样本字段 | 实际结果 | 对本文 IO 边界的验证 |
|---|---|---|
| account snapshot | 现金 `100618.6563`，无持仓 | 支持“accounting 提供现金/持仓事实，TradingPlan 只读消费”的判断 |
| plan input portfolio_context | 每个 trader seat 有 `deployable_cash / approved_buying_power / positions_summary`，均标注 `facts_only/read_only` | 支持“账户/席位事实进入 TradingPlan，但不是交易信号本身”的判断 |
| signals | `000063.SZ / 601668.SH / 601766.SH`，`current_position=0.00`，`target_position=0.17`，`local_intended_target_position_before_position_sizing` 分别约 `0.14/0.18/0.15` | 支持“RL/学习意图、当前持仓、目标仓位三层分开”的判断 |
| PositionSizing | `mode_effective=learning_intent_successor_v1`，status=`degraded`；per-symbol 含 `final_target_position / posterior_scale / posterior_shrink / market_regime_position_cap_4_state_used_for_behavior` | 支持“PositionSizing 是仓位裁剪层，posterior/sizing 字段不得回灌 RL”的判断 |
| orders | 3 条 buy order，含 `symbol / action / quantity / price / value / owner_trader / seat_id / policy_scope` | 支持“orders 是 TradingPlan/OrderBuilder 输出，不是上游选股或 RL 的直接原始字段”的判断 |

本链路结论：

- 当前样本符合本文对 accounting、TradingPlan、PositionSizing、orders 的分层读法。
- `position_sizing.status=degraded` 需要按诊断解释，不能简单读成链路失败；本样本仍生成了受约束的 `final_target_position` 和 orders。
- 现金/席位预算通过 `portfolio_context` 进入计划；最终订单数量仍经过价格、一手约束、policy/sizing/scheduler 等下游规则，不应从单个上游字段直接反推。

### 9A.2 `stock_selection -> TradingPlan -> offline_eval`

抽样来源：

- `runtime_data/stock_selection_history/2026-05-20_stock_selection_by_trader.json`：4 个 trader 均有 `selection_count=20`，feature set 为 `stock_selection_features_v11_1_energy_profile_trader_specific`。
- `reports/trader_plans/2026-05-20/trading_plan_default.json`：plan metadata、signals、diagnostics。
- `runtime_data/trading_plan_offline_eval_last.json`：`run_id=45540a7fa6bf`，`window_end=2026-05-14`，生成时间 `2026-05-17`。

核验结果：

| 样本字段 | 实际结果 | 对本文 IO 边界的验证 |
|---|---|---|
| latest stock_selection | same-day 文件中 `stable/trend/opportunistic/explorer` 均 `selected_symbols=20`，每个 trader 有 selector version、feature set、feature scope | 支持“stock_selection 输出按 trader 的 selected_symbols/scores/metadata”的判断 |
| TradingPlan stock_selection metadata | `snapshot_as_of_date=2026-05-20`，但 `snapshot_path=null`；metadata 中 selector version 仍是 `2026-05-15 ... stable_selector_rerank_v4` | 说明不能仅凭同日期 latest stock_selection 文件推断 TradingPlan 实际消费版本，必须看 plan metadata |
| TradingPlan active signals | 3 条最终 signals 的 `decision_source=trader_rl_incumbent_serving`；抽样对照下不在同日 latest stock_selection `selected_symbols` 中 | 支持“TradingPlan 是多源汇合层，最终信号可以来自 RL serving，不等于 stock_selection selected_symbols 原样透传”的判断 |
| offline_eval | 最新汇总窗口 `2026-05-08..2026-05-14`，5 日 horizon 下 default/stable/trend/opportunistic/explorer 的 `plan_coverage_ratio=1.00`；`candidate.metrics.success=true` | 支持“offline_eval 消费历史 plans 和本地行情，不直接等同于最新日级计划或最新 selector 文件”的判断 |

本链路结论：

- 本文 IO 边界成立：stock_selection 是正式候选/评分输入层，TradingPlan 是多源汇合层，offline_eval 是历史计划评估层。
- 已确认 `2026-05-20` 同日 stock_selection latest 与 TradingPlan metadata 的 selector version 不一致主要是生成顺序问题：TradingPlan 文件写于 **2026-05-20 19:15**，同日 `stock_selection_history` 文件更新于 **2026-05-21 15:53**，registry 更新于 **2026-05-21 16:45**。
- 已确认 `plan_metadata.stock_selection.snapshot_path=null` 是可追溯 metadata 缺口，不是交易行为缺口：`plan_inputs.default.candidate_pool.stock_selection_snapshot_paths` 内已有正确路径，生成流程已能加载 snapshot；根因是 `_prepare_payload_snapshot_context()` 返回的 `snapshot_path` 未赋回 metadata 使用的局部变量。
- 已做无业务行为修复：`trading_plan_generation_service_generate.py` 将解析出的 `snapshot_path` 回填给 `_load_stock_selection_plan_metadata()`；测试已补断言，保证后续 TradingPlan metadata 留痕不会再空。
- 后续消费者仍不得用“同日期 latest selection 文件”倒推某个 TradingPlan 的真实输入；应优先读 `plan_metadata.stock_selection.snapshot_path / stock_selector_version_id` 和 signal `decision_source`。

抽样核验后的总体判断：

- 本文的模块级 IO 依赖图可以解释当前真实样本。
- 真正需要继续推进的不是继续扩写字段清单，而是持续强化“计划实际输入版本”的可追溯、不可误读：消费者必须读 `plan_metadata.stock_selection` 和 signal `decision_source`，不能按日期猜 latest。

## 9B. 基于 `fix-zhishu-1` 归档结论的指数 30 分钟链路增量复核

核验时间：北京时间 **2026-05-24 07:27**。本节只根据 `docs/archive/fix-zhishu-1-archive.md`、正式契约和当前代码接线更新本文数据总账，不改代码、不触发下载、不改 runtime 数据。

### 9B.1 需要修订 `fix-data-1.md` 的原因

- `fix-zhishu-1` 归档结论已记录 `INDEX_MINUTE_30M` 从契约、数据类型、统一下载、metadata、状态服务、只读风险事实、验证报告、回填计划、真实回填到现有下载入口复用的实施收口结果。
- `fix-data-1.md` 原状态仍停在 2026-05-22，主表和 MarketEnv 专项没有纳入指数 30 分钟数据链路。
- 若不补齐，后续看数据 IO 总账时会误以为项目只有 `index_daily` 日线市场事实，漏掉已落地但仍只读的日内结构事实。

### 9B.2 增量链路结论

| 项目 | 当前事实 | 对 `fix-data-1.md` 的修订结论 |
|---|---|---|
| 数据类型 | `DataType.INDEX_MINUTE_30M = "index_minute_30m"` | 应进入采集型数据总表，但标注为固定 4 指数专项，已纳入既有每日自动更新，仍不属于正式交易行为主链 |
| SSOT 路径 | `trad_data/unified/raw/index/minute_30m/{symbol}_minute_30m.csv` | 应进入原始数据与字段样本定位路径 |
| universe | 固定 `000300.SH / 000905.SH / 000852.SH / 399006.SZ` | 应标注固定 4 指数，不能随候选池或交易计划动态变化 |
| metadata | `trad_data/unified/metadata/index_minute_30m.meta.json`，含 `latest_trade_time / bars_per_day_min / bars_per_day_median / time_grid_version` | 应进入状态/覆盖诊断口径 |
| 生产者 | `TushareDownloadHandler` + `UnifiedDataDownloadCore` + metadata manager | 应归入统一下载链路，不得写成新下载器 |
| 第一阶段消费者 | `market_index_risk_facts_service`、`validation_report_service`、状态服务/Web 服务薄封装 | 应归入 MarketEnv facts-only/validation，不得归入正式交易消费者 |
| 输出字段 | `continuous_session_facts_status / retired_continuous_fields`，以及 validation summary ready/status；连续字段 `late_session_return_30m / afternoon_return_30m / intraday_max_drawdown_30m / close_location_30m` 已退役 | 字段级 IO 主表只保留退役状态；退役原因是本地历史验证显示普通连续值低置信、噪音高、易采矿 |
| 禁止接线 | TradingPlan 行为、PositionSizing、TradingPolicy、Team Gate、订单、RL observation/reward/action、selector registry、模型 latest/history/manifest | 应作为本文 Market/sector facts 红线补充 |

### 9B.3 合理性判断

- 架构判断：该链路复用现有 `DataType`、统一 raw 路径、统一下载核心、metadata、状态服务和验证报告，没有形成第二套行情主链。
- 风险判断：最大风险不是数据落盘，而是把尾盘收益、日内回撤等低置信连续 facts 重新采矿并误接成正式交易信号、仓位上限、Team Gate 或 RL 特征；这些连续 facts 已退役。
- 执行判断：`fix-data-1.md` 应补齐索引和边界，不应继续扩写成新的流程、门禁或长期报告项；后续是否接正式模型必须由增量解释力评估另行证明。

## 10. 下一步建议

- 推荐方案：先不要推进 `INDEX_MINUTE_30M` 正式交易接线；下一步应继续核对既有每日自动更新的稳定性，并用 validation report 对比日线 baseline 是否存在稳定增量解释力。
- 已完成建议保留：此前发现的 `snapshot_path=null` metadata 缺口已修复；仍建议做一次新 TradingPlan 小样本生成或等待下一次日更计划，确认新产物的 `plan_metadata.stock_selection.snapshot_path` 已稳定落盘。
- 备选方案：做 `accounting / paper / positions` 专项下钻，确认账户、持仓、现金、T+1 锁定、paper event 与 TradingPlan/OrderBuilder/offline_eval 的字段边界。
- 数据族评估备选：按 `stock_daily -> stock_behavior -> market_env_daily_facts -> sector/moneyflow -> accounting -> offline_eval` 做使用面评估。这个方式更适合判断哪些数据值得继续维护、补齐或降级。
- 不建议现在做文件删除或迁移；当前文档能支持依赖判断，但删除还需要逐文件消费者审计。
