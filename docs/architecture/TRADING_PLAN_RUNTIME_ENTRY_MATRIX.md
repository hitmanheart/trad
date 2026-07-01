# 文件路径：docs/architecture/TRADING_PLAN_RUNTIME_ENTRY_MATRIX.md
# 文件名：TRADING_PLAN_RUNTIME_ENTRY_MATRIX.md
# 文件职责：定义交易计划 current formal / workflow-visible / research-only 的运行时入口矩阵，防止读侧混线与 legacy 回流。

# 交易计划运行时入口矩阵

## 结论小结

- 当前交易计划运行时只保留 3 类读法：
  - `current formal`：正式当前计划
  - `workflow-visible`：工作流可见计划
  - `research-only`：研究/对照/回放计划
- 自 `2026-06-30` 起，official current formal 已收口为 `final only`。
- `trading_plan_default.json` 不再作为 current formal 落盘产物；若在历史样本里出现，只能按 legacy official historical readback 理解，不是第三类业务计划。
- `trading_plan_governed_final.json` 是当前 governed 只读对照入口。
- `trading_plan_governed_default.json` 已退役删除，不得再作为任何运行时入口或 UI 展示入口。

## 1. current formal

- 语义：
  - 当前正式计划，只回答“今天正式执行口径是什么”。
- 允许文件：
  - `reports/trader_plans/<as_of_date>/trading_plan_final.json`
  - `reports/trader_plans/<as_of_date>/trading_plan_governed_final.json`（仅 governed 只读对照）
- 不允许文件：
  - `trading_plan_baseline.json`
  - 任意 `per-trader` 计划
  - 任意 replay / sandbox / reset archive 研究计划
  - `trading_plan_governed_default.json`
- 当前 helper：
  - `resolve_current_formal_team_plan_path(..., governed=False|True)`
- 当前消费者：
  - `trading_plan_briefing_service`
  - `trading_plan_offline_evaluation_service` 的 governed current 读取
  - 任何正式“当前计划”消费者

## 2. workflow-visible

- 语义：
  - 工作流已经产出、页面和历史对照可以展示的计划。
  - 允许在 final/default 缺失时，显示 `baseline` 作为“流程已产生可见计划”的证据。
- 允许文件：
  - `trading_plan_final.json`
  - `trading_plan_baseline.json`
- 历史兼容补充：
  - 若旧样本目录仍包含 `trading_plan_default.json`，页面/历史对照可把它当 legacy 样本文件读取，但不得再把它解释成 current formal 当前入口。
- 不允许文件：
  - `trading_plan_governed_default.json`
  - 任意 research-only / replay / sandbox 计划
- 当前 helper：
  - `resolve_workflow_visible_formal_team_plan_path(...)`
- 当前消费者：
  - 交易计划页面 workflow 历史 / 状态读板
  - 同日计划对比和流程可见性展示

## 3. research-only

- 语义：
  - 只用于研究、回放、对照、诊断，不得冒充正式 current 或 workflow-visible。
- 典型位置：
  - `runtime_data/reset_archives/**/reports__trader_plans`
  - `runtime_data/held_action_replay_sandboxes/**`
  - 其他 replay / compare / sandbox 计划根
- 允许用途：
  - offline compare
  - replay evidence
  - 研究诊断
- 禁止用途：
  - 覆盖 `reports/trader_plans/*`
  - 覆盖正式 latest/history/manifest
  - 进入 UI 当前正式计划读法
  - 进入 briefing 当前正式输入源

## 4. governed 边界

- `trading_plan_governed_final.json`
  - 当前 governed 只读对照主文件
  - 允许进入 briefing `input_sources.trading_plan_governed_final`
  - 允许进入 UI/诊断只读对照
- `trading_plan_governed_default.json`
  - 已退役删除
  - 不得再读取
  - 不得再展示
  - 不得再暴露兼容 key
  - 测试仅允许保留“确认它不存在/不再生成”的负向护栏

## 5. 固定误读防线

- 不得把 `default` 读成第三类业务计划。
- 不得把 `baseline` 读成 current formal。
- 不得把 `governed_final` 读成正式执行订单来源。
- 不得把 research-only 计划根读成正式计划根。
- 不得因 legacy 文件名仍出现在历史文档或负向测试中，就恢复运行时兼容。

## 6. 最小验证

- Docker/app：
  - `pytest -q -o addopts='' tests/unit/zservices/trading/test_trading_plan_generation_shared_plan_file_semantics.py`
  - `pytest -q -o addopts='' tests/unit/test_trading_plan_briefing_service.py`
  - `pytest -q -o addopts='' tests/ui/pages/test_trading_plan_page.py`

## 7. direct-read 分层清单

- `current formal`
  - 应优先走 `resolve_current_formal_team_plan_path(...)`
  - 新增或修订消费者时，不得再把 `trading_plan_default.json` 写成 helper 失败后的外部 fallback
  - 当前已收口的代表消费者：
    - `trading_plan_briefing_service`
    - `review_case_pack_service`
    - `scheduler_core_mixin`
    - `scheduler_selection_mixin`
    - `trade_switches_page`
    - `trade_gate_review_page`
    - `trading_plan_page`
    - `evidence_chain_freshness_service`
    - `paper_trading_feedback_service`
    - `d1d2_evidence_chain_service`
    - `rl_step_c_system_review_service` 的 smoke 只读样本解析

- `official historical readback`
  - 这些消费者读取历史目录里既有的 `reports/trader_plans/*/trading_plan_default.json`，语义是“读取既有正式历史样本”，不是“判断今天 current formal 是什么”
  - 当前应优先走 `resolve_official_historical_team_plan_path(...)` 或 `iter_official_historical_team_plan_paths(...)` 这类历史读回 helper，不应混入 current formal helper
  - 代表位置：
    - `profit_path_diagnostics_service`
    - `review_case_pack_service`
    - `buy_path_compression_trace_service`
    - `fix_jiaqiang_stage1_rootcause_service`
    - `held_action_h3_independent_override_readiness_service`
    - 若干 howto / contract 中明确按 official 历史样本举例的说明

- `research-only / replay / test lane`
  - 这些路径即使也叫 `trading_plan_default.json`，也不属于正式 current 计划语义
  - 代表位置：
    - replay / compare / sandbox 计划根
    - `rl_research_data_service`
    - `system_tools_data_service` 的文件名映射
    - 测试样本构造、负向护栏、研究文档示例

- 固定治理原则
  - 看到 `trading_plan_default.json` 先判断它是在回答：
    - “今天正式 current 是什么”
    - “某段正式历史样本长什么样”
    - “某个研究/回放目录里的计划文件名是什么”
  - 只有第一类应优先改用 `resolve_current_formal_team_plan_path(...)`
  - 第二类应优先改用 official historical readback helper
  - 第三类默认保持隔离，不得误接正式 current 语义
