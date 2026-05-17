# 文件路径：fix-data-1.md
# 文件名：fix-data-1.md
# 文件职责：项目数据总梳理草案；收口“有哪些数据、哪些是采集的、哪些是派生的、哪些高置信、是否持续更新、分别被哪些模块读写”。

# 项目数据总梳理（fix-data-1）

## 结论小结

- 结论：项目**有分散的数据治理文档和目录 SSOT**，但**没有一份天然覆盖全局的单页总账**；这份 `fix-data-1.md` 是第一份全局梳理底稿，不应被理解为“所有函数级 IO 已人工审完”。
- 现成相关文档：
  - `docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md`：数据存储、元数据、缺口治理的母文档。
  - `trad_data/unified/raw/DATA_CATALOG.md`：统一数据目录 SSOT，当前最接近“原始数据目录总表”。
  - `docs/howto/add_new_data_type_checklist.md`：新增数据类型接入清单，偏接入流程，不是总览。
  - `README.md`：当前正式入口和 runtime SSOT 索引。
- 当前判断：数据链路不是“没有”，而是**分层存在**；原始采集、派生事实、诊断/影子/研究层、正式评估层都已经有产物，但口径分散。
- 2026-05-15 二次纠偏：用户真正关注的是**模块间交互数据字段**，不是生成物文件清单；所以本文后续重点应看“哪个模块读哪些字段、产出哪些字段、下游怎么解释这些字段”。
- 本文证据来源：
  - 文档入口：`README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md`、`trad_data/unified/raw/DATA_CATALOG.md`。
  - 代码入口：`config/data_download_config.py`、`share/types/business/data_types.py`、`zservices/data/*`、`zservices/market_env/*`、`zservices/trading/*`、`zservices/training/*`、`zservices/preflight/*`、`zservices/jobs/*`、`zui/*`、`tools/*`。
  - 本地事实：抽样检查 `trad_data/unified/raw/*`、`runtime_data/*_last.json`、`runtime_data/background_services/scheduler.json`。
  - 静态扫描：生产 `.py` 文件中命中数据路径的文件约 `241` 个、路径记录约 `927` 条，临时扫描结果写入 `runtime_data/tmp/fix_data_1_py_source_path_scan.json`。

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
- 人话：这版能回答“项目数据大图、主链和高风险输入输出在哪里”，但还不是“可用于删除/迁移任何数据文件的最终审计报告”。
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
| `structure_intent_fullscope` | `runtime_data/tmp/structure_intent_fullscope/{structure_intent_report_last.json,structure_intent_report_history,structure_intent_manifest_last.json}` | `zservices.preflight.structure_intent_phase1a_probe_service` | LGBM v11.1、trading policy continuation shadow、style_fit/ICIR 只读读板 | 高（仅限 v11.1 两个正式结构字段） | 已接入 best-effort 自动刷新 |
| `market_env_daily_facts` | `runtime_data/market_env_daily_facts_last.json` + 按日事实文件 | `zservices.market_env.daily_facts_runtime`、scheduler market_env 任务 | `trading_plan_generation`、`RL training`、`regime_similarity`、`validation` | 高 | 持续更新 |
| `market_breadth_daily` | `runtime_data/market_breadth_daily_last.json` + history | `zservices.market_env.market_breadth_service` | `market_env_validation`、`trading_plan_brief`、`weekly_governance_review`、`position_sizing` | 高 | 持续更新 |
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

这类产物的共同点是：**可以看，但不能默认当正式行为输入**。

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

### 4.1 这次抽样看到的现实状态

- `runtime_data/background_services/scheduler.json` 显示调度器仍在运行，最后心跳时间是 **2026-05-15 08:13:37 +08:00**。
- 原始数据抽样最新日期：
  - `stock_daily / fundamental / share_capital / index_daily / ths_daily` 最新到 **2026-05-13**。
  - `moneyflow_ind_ths / moneyflow_cnt_ths` 最新到 **2026-05-13**。
  - `stock_basic` 最新到 **2026-05-02**。
  - `fina_indicator` 最新到 **2026-03-31**。
- 派生数据抽样最新日期：
  - `market_env_daily_facts_last.json`：**2026-05-14**。
  - `market_breadth_daily_last.json`：**2026-05-14**。
  - `stock_behavior_last.json`：**2026-05-14**。
  - `trading_plan_brief_last.json`：**2026-05-14**。
  - `trading_plan_offline_eval_last.json`：**2026-05-14**。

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
- **月度更新**：
  - `STOCK_BASIC`
  - `MACRO`
  - `THS_INDEX`
  - `THS_MEMBER`
- **季度更新**：
  - `FINA_INDICATOR`

### 5.2 这次看到的“持续更新”结论

- **是持续更新的**：调度器在跑，多个关键 latest 文件在 2026-05-14 / 2026-05-15 有更新时间。
- **不是所有数据都日更**：`stock_basic`、`fina_indicator` 这类本来就是月度/季度节奏。
- **不是所有派生层都同频更新**：`weekly_governance_review`、`position_sizing_posterior`、`score_return_calibration` 这类本来就是周期更新。
- **不是所有侧边数据都已统一自动化**：`news/policy` 这一块目前仍更像侧边系统，不宜直接和正式交易主链等价。

## 6. 哪些模块把这些数据当输入或输出

### 6.0 生产代码扫描结果

本轮对生产 `.py` 文件做了数据路径静态扫描，按模块族得到如下结果：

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
- `market_breadth_daily`
  - 输出给：
    - `trading_plan_brief`
    - `weekly_governance_review`
    - `market_env_validation`
    - `position_sizing` 的市场宽度辅助事实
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
    - `stock_selection_features_v11_1_energy_profile_trader_specific` 中，`trend / opportunistic / explorer` 启用上述 5 个 energy profile 字段。
    - `stable` 明确排除上述 5 个 energy profile 字段，只使用 `relative_strength_20d / volume_ratio_10d` 作为个性因子。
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
| `market_env` | `trading_plan_generation / position_sizing / RL evaluation / context_hub` | 输入 schema：指数 `trade_date / close / open / high / low / volume`，可选 `pct_chg / amount / pre_close`；板块 `ts_code / trade_date / close / pct_change / vol / turnover_rate`；宏观 `trade_date / indicator_name / value`；输出：`environment / confidence / probability_distribution / volatility_state / trend_direction / trend_strength / risk_level / suggested_cap_factor / model_version` | 给交易计划、仓位和评估提供市场状态 | 高：有 `share/contracts/market_env_contracts.py` |
| `stock_selection + market_env + accounting + RL serving` | `trading_plan_generation` | 输入合流：`selected_symbols / scores`、`market_env.*`、账户/持仓 `current_position / avg_cost / sellable_shares / locked_shares_today / deployable_cash`、RL `training_run_id / training_manifest_path / rl_manifest_path / rl_artifact_id / rl_signature_summary`、学习意图 `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders` | 生成最终信号、订单、诊断 | 高：正式计划样本和契约均确认 |
| `trading_plan_generation` | `trade_gate / UI / offline_eval / accounting` | `plan_metadata.as_of_date / trader_type / generator_id / market_env / stock_selection / rl_runtime`；`signals[*].symbol / target_position / confidence / selection_score / team_score / owner_trader / seat_id / decision_source / policy_entry_score / current_position / delta_target_position`；`trading_plan.orders[*].symbol / action / action_type / quantity / price / value / owner_trader / seat_id / policy_scope` | 模块间最核心“信号与订单”契约 | 高：有 `TradingPlanArtifact.validate_minimal()` 和运行样本 |
| `position_sizing` | `trading_plan_generation / diagnostics / UI` | 输入：`policy_original_target_position / policy_adjusted_target_position / current_position / market_regime_position_cap_4_state / posterior_scale / posterior_shrink / bayes_edge / volatility_annualized`；输出：`final_target_position / target_position / delta_target_position / market_regime_position_bucket_4_state / market_regime_position_cap_4_state_used_for_behavior / reasons` | 把原始目标仓位裁剪为正式仓位 | 高：正式计划样本确认；注意这是资金/仓位高风险边界 |
| `rebalance_scheduler` | `trading_plan_generation / orders` | 输入：`current_position / final_target_position / local_urgency_before_rebalance_scheduler / desired_delta_position`；输出：`scheduled_delta_today / scheduled_target_today / blocked_reasons / notes / target_position_source` | 把目标仓位拆成当日可执行节奏 | 高：契约校验和样本确认 |
| `team_seat_budget / team_account_exposure` | `trading_plan_generation / risk diagnostics` | `owner_trader / seat_id / deployable_cash / reserved_cash / approved_buying_power / max_gross_exposure / constraints_applied / same_symbol / industry_exposure / theme_exposure / summary` | 控制团队席位、现金、同票/行业暴露 | 中高：样本确认，字段层级较深仍需专项审计 |
| `trading_plan_offline_eval` | `score_return_calibration / position_sizing_posterior / promotion_evidence / weekly_governance` | `window_start / window_end / trader_type / horizon / universe / candidate / candidate_governed / baselines / plan_coverage_ratio / missing_days` | 用历史窗口评估计划质量和仓位后验 | 高：正式评估样本确认 |
| `score_return_calibration` | `position_sizing_mode_policy / exit_policy / weekly_governance` | 输入：`offline_eval_history_dir / plan_root / trader_types / horizons_days / score_fields_* / bucket_edges`；输出：`ready_for_governed_enforce / ready_for_paper_enforce / samples_by_horizon / n_samples_total / results` | 把分数校准为收益证据 | 中高：有 dataclass 与样本 |
| `position_sizing_posterior` | `position_sizing(bayes_kelly)` | 输入：`offline_eval_history_dir / horizons_days / trader_types / min_windows_per_trader / edge_definition / bayes_cfg`；输出：`ready_for_governed_enforce / ready_for_paper_enforce / traders_ready_count / windows_used / governed / paper` | 给 Bayes/Kelly 仓位提供 trader 可信度 | 中高：有 dataclass 与样本 |
| `UI/app` | `scheduler` | 请求外壳：`request_id / request_type / source / requested_at / payload / not_before / payload_hash`；典型 payload：`data_types / download_mode / as_of_date / trader_types / horizons / window_end / mode_a / mode_b / apply_mode` | 跨容器任务交互，不直接表达交易语义 | 高：有 `task_request_inbox.py` |

字段级结论：

- **正式主链字段**主要集中在：`stock_selection_by_trader`、`market_env`、`signals`、`orders`、`diagnostics.position_sizing`、`diagnostics.rebalance_scheduler`、`trading_plan_offline_eval.results`。
- **LGBM v11.1 特征字段**当前已经拆清楚：`structure_pullback_quality / structure_distribution_risk_score` 是四个 trader 共享正式结构特征；`relative_strength_20d / volume_ratio_10d` 是 `stable` 个性因子；`amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / energy_stall_risk / quiet_pullback_quality` 是 `trend / opportunistic / explorer` 个性量能画像特征。这些字段只授权 LGBM selector 使用和只读解释，不代表自动授权 RL、订单、仓位或交易政策主链。
- **仓位相关字段**是最高风险字段：`target_position / final_target_position / delta_target_position / market_regime_position_cap_4_state / posterior_scale / posterior_shrink / scheduled_delta_today`。
- **RL 学习意图字段**不能和仓位执行结果混读：`local_intended_target_position_before_position_sizing` 表示 position_sizing 前的本地学习意图；`target_position / final_target_position` 才是裁剪后的行为字段。
- **只读解释字段**不能反向接主链：`score_style_fit_source`、`structure_intent_*`、`review_case_pack`、`context_hub` 等字段更偏解释/诊断，不能自动改变订单或仓位。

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
| `runtime_data/trader_rl_incumbent_registry.json` | RL 当前入选产物登记 | RL training / eval | serving、training、governance | 中高 | 版本与产物追踪锚点 |
| `runtime_data/tmp/rl_training_batch_last.json` | 训练批次元数据 | RL 训练准备 | training worker、diagnostics | 中 | 临时/研究性质更强 |
| `runtime_data/tmp/active_training_tasks.json` | 活跃训练任务快照 | scheduler | UI、运维、任务协调 | 中高 | 运行态快照，不是正式事实层 |

结论：

- 上表只用于定位字段样本和运行时证据，不是本文主结论。
- 真正的主结论以上一节“模块间字段级输入输出主表”为准。
- 真要改字段语义、删除字段或迁移字段，必须沿生产者、修改者、消费者逐项追踪。

## 7. 待审计清单与边界

- `news / policy` 子系统：存在，但还没像主交易链一样完成一张“所有输入/输出/消费者”的统一总表。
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

## 9. 建议的下一步

- 如果要继续把这份梳理做成更稳的“总目录”，下一步建议补两张表：
  1. **模块字段 IO 总表**：模块、输入字段、输出字段、字段来源、字段消费者、是否影响正式交易。
  2. **高风险字段追踪表**：`target_position`、`delta_target_position`、`market_regime_position_cap_4_state`、`local_intended_target_position_before_position_sizing`、`local_urgency_before_rebalance_scheduler` 等字段的生产者、修改者、最终消费者。
- 如果只想先查“一个字段到哪去了”，优先看：
  - `trad_data/unified/raw/DATA_CATALOG.md`
  - `docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md`
  - `README.md` 中的 SSOT 索引
  - `docs/howto/add_new_data_type_checklist.md`
