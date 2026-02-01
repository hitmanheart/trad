# QUANT 系统（A股 long-only）

- 结论小结
  - 本仓库的目标不是“预测”，而是把“能否交易/为何交易/证据是什么”固化为可回放事实（SSOT），并通过离线对照/回测驱动可验证的迭代。
  - 当前生产语义：只生成次日交易计划（落盘为 SSOT），不自动下单；任何会改变交易行为的升级必须走发布级（代码+git），禁止 UI/运行时开关自动 enforce。
    - 例外（paper lane）：允许在周末证据任务后自动落地到 `runtime_data/paper_active/`（可审计/可回滚，不改写 git 跟踪配置）。
  - 文档口径（按用途分层）：
    - 工作规范（跨项目通用）：`DESIGN.md`
    - 项目级契约/SSOT 索引（项目特定）：`docs/architecture/PROJECT_CONTRACTS.md`
    - 当前阶段工作项总入口：`my/fix-wanshan.md`

## 1) 快速开始

- 启动服务（推荐：后台调度器常驻 + UI 按需）
  - 后台调度器（常驻，负责 daily_workflow 等）：`docker compose up -d scheduler`
  - Web/UI（按需）：`docker compose up -d app`
- Web/UI（Streamlit）
  - http://localhost:8501
  - 说明：Web/UI 不内嵌启动调度器；避免双调度器导致重复任务/重复落盘（SSOT 污染）。

## 2) 赚钱闭环（最小可验证链路）

- 核心链路：本地数据（SSOT）→ 选股快照（SSOT）→ 交易计划落盘（SSOT）→ 离线评估/对照报告（SSOT）→ 晋升证据（SSOT）→ 人工审核确认（ack，仅记录，不触发自动切换）
- MoE 选股排序策略的“证据驱动”纪律（避免拍脑袋 / 避免技术债）
  - 生产默认：`weighted_average`（使用 MoE 融合后的 `expected_return * final_confidence` 做 TopK 排序；最稳健、口径最一致）
  - shadow/研究：允许 `max_confidence` / `majority_vote` 作为对照组参与周对照与离线评估；不得直接改变生产默认行为
  - 淘汰窗口（6 周）：若对照策略在“成本后净收益/回撤/换手”等综合评分上无稳定优势（或明显更差），则进入“可删除候选”（到期清理，保持干净统一）
  - 晋升窗口（8 周）：仅当对照策略在前 6 周显著占优，才进入额外 2 周加测；8 周结束仍稳定占优才允许讨论晋升为生产默认（发布级变更，可回滚）
- 交易计划赚钱语义基线（发布级，确定性）
  - default/team plan 会在 signals 的基础上应用 TradingPolicy（现金比例/最大换手/入场阈值/止盈分批卖/止损分级减仓等），并把证据与参数快照写入 diagnostics.trading_policy（facts-only，可回放、可审计）。
  - 换手率口径（统一）：单日换手率 = 当日成交额 / 组合净值；买入更严格、卖出稍宽松。
- 数据更新（daily_workflow.data_collection）语义（发布级，确定性）
  - 交易日：默认只拉“今天”；若上一交易日出现任一 `DAILY_UPDATE_DATA_TYPES` 下载失败，则在拉取今天前先对上一交易日执行一次 `force=True` 重拉（补 1 日洞）。
  - 交易日（兜底）：若连续 2 个上一交易日都“不完整”（缺记录或任一类型失败），则自动触发一次 `weekly_redownload` 语义（无 cron）：对最近 5 个交易日执行 `force=True` 覆盖式回填；完成后再拉取今天。
  - 非交易日（周末/节假日）：直接 `skipped`（不计失败），避免噪声失败污染状态面板。
- canonical 入口（以代码事实为准）
  - 交易计划生成：`zservices/trading/trading_plan_generation_service.py`
  - 离线评估：`zservices/trading/trading_plan_offline_evaluation_service.py`（执行语义：`backtest/engine/real_daily_backtest.py`，T+1 open 强防 lookahead）
  - 门禁对照（facts-only）：`zservices/trading/trade_gate_offline_compare_service.py`
  - 晋升证据（facts-only）：`zservices/trading/promotion_evidence_service.py`
  - 调度器（唯一）：`zservices/jobs/data_update_scheduler/scheduler.py`
  - 数据下载（SSOT）：`zservices/data/download_facade.py`（对外 facade）→ `zservices/data/unified_download_service.py`（组合层）→ `zservices/data/core/unified_download_core.py`（Core）
    - 历史 shim：`zservices/data/data_download_service_impl.py` 已删除，禁止引用。

## 3) SSOT（单一事实源）索引

- 交易日历（唯一 SSOT）
  - `trad_data/unified/trading_calendar.csv`
- Stock selection snapshots (daily SSOT; consumed by plan generation/offline replay)
  - `runtime_data/stock_selection_history/{YYYY-MM-DD}_stock_selection_by_trader.json`
  - Schema v2 (canonical; required)
    - `stock_selection_by_trader.<trader>.selected_symbols: list[str]`
    - `stock_selection_by_trader.<trader>.scores: list[float]` (index-aligned to `selected_symbols`)
  - If you see `snapshot_scores_schema_legacy_unmigrated`, migrate local history (backs up originals under `temp/stock_selection_history_legacy_backup/<timestamp>/`)
    - `docker compose exec -T app sh -lc "cd /app && PYTHONDONTWRITEBYTECODE=1 python tools/migrate_stock_selection_snapshots_to_v2.py"`
- StockSelector 配置（生产读取入口；只读展示于系统概览页）
  - 基础配置（SSOT）：`config/config.json -> stock_selector`
  - 版本覆盖（runtime SSOT，供灰度/治理）：`runtime_data/stock_selector_registry__{env_tag}.json -> current.config`
  - MoE 选股排序策略（只影响 MoE 模式下的 TopK 排序，不改变单标的 MoE 决策融合）
    - `stock_selector.moe_selection_score_strategy`
    - 支持：`weighted_average`（默认；expected_return*confidence）/ `max_confidence` / `majority_vote`
- 交易计划落盘（次日计划）
  - `reports/trader_plans/{YYYY-MM-DD}/trading_plan_*.json`
  - `reports/trader_plans/{YYYY-MM-DD}/trading_plan_autogen_preview_*.json`（shadow lane：只用于离线对照/晋升证据，不影响生产交易语义）
- D1/D2 证据链护栏（facts-only，daily_workflow 主链路护栏）
  - `runtime_data/d1d2_evidence_chain_last.json`（+ history）
  - 生成时机：`TRADER_PLAN_EXPORT` 之后（同一工作流内），在 `SIGNAL_GENERATION` 前执行校验
  - 语义：关键口径缺失会 fail-fast 阻断下游，避免“坏产物”继续污染 SSOT/评估结论
  - 硬校验（摘要）：计划/快照存在、universe_exclusions 可解释、executable_orders.summary 存在、plan_metadata.cost_model 可追溯
- 本地行情覆盖预检（facts-only；计划生成链路使用；失败也会落盘便于排障）
  - `runtime_data/local_market_data_preflight_last.json`（+ history）
- 离线评估/对照/晋升证据
  - `runtime_data/trading_plan_offline_eval_last.json`（+ history）
  - `runtime_data/trade_gate_offline_compare_last.json`（+ history）
  - `runtime_data/promotion_evidence_last.json`（+ history）
  - `runtime_data/trading_policy_tuning_last.json`（+ history，facts-only：综合评分网格调参报告；不自动修改生产参数；paper 可基于该证据自动落地）
  - `runtime_data/paper_active/trading_policy_config.json`（paper-active：由自动进化/人工确认写入；计划生成会优先读取）
  - `runtime_data/paper_active/paper_auto_evolution_last.json`（paper 自动进化回执：apply/skip/原因/闸门）
  - `runtime_data/paper_active/trader_model_overrides.json`（paper-active：trader 信号源覆盖（含 AutoGen champions 晋升））
  - `runtime_data/paper_active/paper_autogen_promotion_last.json`（paper AutoGen 晋升回执：apply/skip/原因/闸门）
  - `runtime_data/paper_active/risk_management_overrides.json`（paper-active：风控阈值覆盖（paper-only），供 RiskManager/计划生成链路读取）
  - `runtime_data/paper_active/paper_risk_management_promotion_last.json`（paper 风控晋升回执：apply/skip/原因/闸门）
  - `runtime_data/autogen_champions_last.json`（+ history，facts-only：AutoGen 冠军策略快照；不直接改变生产交易语义）
  - `runtime_data/market_env_trader_weight_policy_last.json`（+ history，monitoring-only：MarketEnv→Trader 权重影响校准策略 SSOT）
  - `runtime_data/manual_review_ack.json`（KV 快照）
  - `runtime_data/promotion_ack_history.jsonl`（append-only）

## 4) 架构与分层（避免脑裂）

- 分层依赖方向以 Import Linter 合约为准（见 `pyproject.toml`）：`zui -> zservices -> zcore -> zinfra`
- 跨层装配（Composition Root）唯一合法位置：`bootstrap_app_services.py`（必须保持“薄”，禁止在组合根里发明业务规则）
- 兼容面清单（非迁移 shim）
  - `strategies/moe/expert_models.py`（稳定 re-export）
  - `trad_data/loader/data_loader.py`（生产仍在用）

## 5) 质量闸门（容器内执行）

- 语法闸门（无产物，不生成 `*.pyc`）
  - `docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"`
- ruff
  - `docker compose exec -T app sh -lc "cd /app && ruff check --select E,F,B,I,UP ."`
- mypy
  - `docker compose exec -T app sh -lc "cd /app && mypy --strict ."`

## 6) 文档入口

- 最高约束：`DESIGN.md`（仅工作规范）
- 项目级契约/SSOT 索引：`docs/architecture/PROJECT_CONTRACTS.md`
- 下一阶段工作总入口：`my/fix-wanshan.md`
- 上一阶段闭环归档：`my/fix-liucheng.md`
- 技术实现与操作指南（以代码事实为准）：docs/（优先看 docs/architecture/*、docs/implementation/*）
  - MarketEnv→Trader 权重影响（证据闭环校准，monitoring-only）：`docs/rfc/0004-market-env-trader-weight-calibration.md`

## 7) 能力索引（按目录）

- 调度与任务：`zservices/jobs/data_update_scheduler/`
- 交易与评估：`zservices/trading/`、`backtest/engine/`
- 执行抽象（未来 paper/实盘边界）：`zcore/execution/`
- UI：`zui/`、`web_ui.py`
- 数据与 SSOT：`trad_data/`

---

备注：历史规划/长篇实现说明已从主 README 移除，以避免与当前“赚钱闭环+分层契约”主线产生脑裂；如需追溯请使用 git 历史。
