# 文件路径：docs/flows/trading_plan_offline_eval_promotion_review_chain.md
# 文件名：trading_plan_offline_eval_promotion_review_chain.md
# 文件职责：梳理“trading_plan_offline_evaluation_service → promotion_evidence → manual_review/promotion_review → ack → paper lane apply”的证据链路（分层/契约/DI/测试策略）。

- 结论小结（面向赚钱闭环，最小必要）
  - 该链路的定位是“证据 + 人工审核”，默认不自动改变生产交易行为；真正影响生产计划生成的仅是“离线评估派生的仲裁权重 SSOT”（但它也有 carry-forward 上限与显式 diagnostics）。
  - 权威事实口径：全部基于本地 SSOT 文件（`runtime_data/*`、`reports/trader_plans/*`、`trad_data/unified/raw/*`）；本链路（离线评估/promotion_evidence/门禁对照）属于红线层，不得触网取数；复盘归因、经验提炼等绿线层不受此约束，但不得反向影响本链路输入。
  - 当前实现整体符合分层约束：scheduler 负责编排；zservices 产出 evidence SSOT；zui 只做展示/ack；ack 独立 SSOT；paper lane publish 仅写 `runtime_data/paper_active/*` 并可回滚。

- Step 1 需求理解
  - 业务目标
    - 把“是否值得把 governed 口径纳入下一阶段”的讨论，固化为可回放的 evidence（离线评估/晋升证据/门禁）+ 人工 ack。
    - 避免“UI/脚本各自拼装门禁语义”导致脑裂；避免把数据缺口/任务失败伪装成“看起来成功”的建议。
  - 影响模块（按分层）
    - Scheduler 编排层：`zservices/jobs/data_update_scheduler/scheduler_training_mixin.py`
    - Trading Evidence 服务层：
      - 离线评估：`zservices/trading/trading_plan_offline_evaluation_service.py`
      - 晋升证据：`zservices/trading/promotion_evidence_service.py`
      - paper lane 自动落地：
        - TradingPolicy：`zservices/trading/paper_auto_evolution_service.py`
        - 风控 overrides：`zservices/trading/paper_risk_management_promotion_service.py`
    - Governance（ack）层：`zservices/governance/manual_review_ack_service.py`、`zservices/governance/manual_review_item_ids.py`
    - UI 展示层：`zui/services/manual_review_data_service.py`、`zui/pages/promotion_review_page.py`、`zui/pages/manual_review_page.py`
  - 输入输出（SSOT）
    - 输入（只读）：`reports/trader_plans/<YYYY-MM-DD>/*.json`、`runtime_data/raw_snapshot_coverage_last.json`、`runtime_data/paper_trading_feedback_last.json`
    - 输出（可回放）：`runtime_data/trading_plan_offline_eval_last.json`（+ history）、`runtime_data/promotion_evidence_last.json`（+ history）、`runtime_data/manual_review_ack.json`（+ history）
    - paper lane 输出（仅 paper 生效）：`runtime_data/paper_active/*`

- Step 2 方案对比（High：两套可行方案）
  - 方案 A（最小入侵，推荐）
    - 维持“函数式服务 + SSOT 文件路径”作为主要契约（manual DI），用单测与契约文档约束字段形状。
    - 收益：改动小、可回滚、对赚钱闭环最直接（证据可回放、建议可审计）。
    - 风险：类型/字段口径只能靠测试与文档维持；新增字段容易被下游忽略。
  - 方案 B（长期最优，非必需）
    - 为 offline_eval / promotion_evidence / ack 建立 `share/contracts/*` TypedDict/Protocol 契约，并将 scheduler 的编排输入输出抽成稳定“证据流水线接口”，再纳入 DI container 注册。
    - 收益：跨模块契约更清晰，后续演进更稳。
    - 代价：涉及更多文件与导入面治理，容易触及分层边界，短期 ROI 不一定高。

- Step 3 关键确认点（本文件给出默认决策）
  - 默认采用方案 A（最小入侵）：不强推 DI 改造，不引入新的 publish 自动化。
  - 任何“影响生产交易行为”的动作仍必须走 `evidence -> decision -> ack -> publish`（publish 仅允许发布级或 paper lane）。

- Step 4 反脑裂调研（关键证据入口）
  - 离线评估入口（scheduler）：`_execute_trading_plan_offline_eval` 会产出 offline_eval，并派生 promotion_evidence / paper lane apply。
  - 晋升证据入口：`generate_promotion_evidence_report(write=True)` 只读 SSOT 并写入 `promotion_evidence_last.json`。
  - 人工审核入口：`zui/services/manual_review_data_service.py::list_pending_manual_reviews`
  - ack 口径（稳定）：`zservices/governance/manual_review_item_ids.py`

- Step 5 契约优先（Contract First：最小稳定字段）
  - offline_eval SSOT（`runtime_data/trading_plan_offline_eval_last.json`）
    - 必备字段：`run_id`、`generated_at`、`window_end`、`results: {<trader>__<h>: {...}}`
    - 证据链增强字段：`inputs.plan_diagnostics_window_end`（供 d1d2 证据链核验）
    - scheduler 允许在生成 offline_eval 前，先对最近窗口做一次“只补缺计划文件”的最小补链：
      - 只补 `reports/trader_plans/{day}/trading_plan_{default|stable|trend|opportunistic|explorer}.json`
      - 前提是 `runtime_data/stock_selection_history/{day}_stock_selection_by_trader.json` 已存在
      - 固定 `generate_if_missing` 语义，不覆盖已有历史计划
      - 目的：避免把“计划导出漏跑”误判成 offline_eval/paper_feedback 的业务缺口
  - promotion_evidence SSOT（`runtime_data/promotion_evidence_last.json`）
    - 必备字段：`run_id`、`generated_at`、`recommendation.status/decision/reason`
    - 门禁输入：`inputs.raw_snapshot_coverage_audit`（来自 `runtime_data/raw_snapshot_coverage_last.json`）与 `inputs.paper_trading_feedback_gate`
    - raw snapshot 当前尾端口径：若 `runtime_data/required_open_day_snapshot_gap_repair_last.json` 已与本次 `window_end` 对齐，则硬门禁优先读取其中的 `missing_required_end_day_keys`；`raw_snapshot_coverage_last.json::summary.missing_required_total` 继续保留给历史治理，不得把老历史缺口直接当成当前窗口阻断。
  - ack SSOT（`runtime_data/manual_review_ack.json`）
    - 仅记录“已审核/已知悉”，不得触发自动切换
    - item_id 稳定规则（必须与代码一致）：
      - `promotion_evidence:{report_id}`（report_id = run_id || generated_at || 'last'）
      - `paper_auto_evolution:{window_end}`
      - `paper_risk_management_promotion:{window_end}`

- Step 6 集成设计（依赖方向与 DI 装配现状）
  - 依赖方向（现状符合）
    - zui → zservices（允许）
    - zservices → zui（禁止；当前未发现反向依赖）
    - scheduler → zservices（允许，且以 lazy import 降低导入面风险）
  - DI 装配（现状）
    - 本链路的核心服务主要通过“模块函数 + SSOT 路径”协作，属于 manual DI；zinfra.di container 主要用于 UI 的共享资源（config/catalog 等）。
    - 治理建议：短期不强制纳入 DI（避免过度设计）；长期若要纳入，应先在 `share/contracts` 固化 TypedDict，再注册到 container。

- Step 7 验证与测试策略（建议按“语义优先”分层）
  - 单元测试（重点）
    - PromotionEvidence：`tests/unit/zservices/test_promotion_evidence_service.py`（含 manual review ack roundtrip）
    - OfflineEval：`tests/zservices/trading/test_trading_plan_offline_evaluation_service.py` 等
  - 关键路径测试（容器内）
    - `pytest -q tests/unit/zservices/test_promotion_evidence_service.py`
    - `pytest -q tests/zservices/trading/test_trading_plan_offline_evaluation_service.py`
  - 事实核验（不跑回测、不下载）
    - `python tools/diagnostics/d1d2_evidence_chain_report.py`（facts-only evidence chain）

- 风险清单（短期 / 长期）
  - 短期
    - SSOT 文件缺失/空文件被误当“成功”：必须保证 status 与落盘一致（已在数据下载链路修复同类问题，证据链路也应保持该纪律）。
    - item_id 口径漂移导致“无法 ack/误 ack”：必须通过 `manual_review_item_ids.py` 统一生成，并由测试覆盖。
    - 默认计划订单若不尊重 `seat_state_snapshot.approved_buying_power`（人话：该席位今天被允许新增的买入力度），会导致计划建议看起来能买、执行层却报 `Insufficient cash`，进而把真钱能力判断做坏。
  - 长期
    - 证据字段演进没有契约文件护航：建议逐步把关键 SSOT schema 抽到 `share/contracts`，再做更强的契约测试与 import-linter 约束。

- 停止条件（避免过度设计）
  - 若 “offline_eval -> promotion_evidence -> manual review ack” 的 SSOT 与测试已稳定（连续多周产出、无口径漂移、无误导性兜底），则不继续推进 DI 改造。
