<!--
文件路径：fix-xuangu-1.md
文件名：fix-xuangu-1.md
主要功能/职责：记录“选股官/完整模式股票池/评估与训练闭环（A-C）”的真实调研证据、方案与落地进度（避免脑裂开发）。
-->

# fix-xuangu-1（选股官：真实可用的评估+训练闭环）

## 结论小结（先看这里）

- 生产链路已收敛为**单一 Universe**，因此“股票池规模/生成时间/过滤摘要”应以运行态事实（`runtime_data/stock_pool_last.json`）为准。
- “选股官能否赚钱”的关键不是数量，而是**可回放证据**：仓库已具备“周度对照报告 + 深度回测”的 SSOT 落盘与 Web 展示；页面已提供“人类可读摘要 + 原始事实”两层视图（避免过度设计）。
- 监督学习 baseline（MoE 训练任务的一部分）已有 canonical 训练入口：`zservices/training/moe_training_runtime.py`；是否能产出模型取决于本地是否已有足够的 `runtime_data/stock_selection_history/*` 事实。
- RL 训练调度链路的 legacy import surface 已通过 **migration shim** 恢复（符合 `DESIGN.md` Exception 规则）；最小导入验证已通过（as-of 2026-01-13，见“最小验证清单”）。
- 明确边界：本轮不引入 NEWS/POLICY 到选股闭环；任何需要网络数据的路径要么显式禁用，要么在离线模式 fail-fast，不做静默兜底。

## 当前状态（as-of 2026-01-13）

- A（展示层）：✅ 已具备 Universe 元数据展示（含过滤摘要）与 MoE 周对照“人类可读摘要 + 原始事实”展示。
- B（训练/策略消费）：✅ 已具备训练入口 + 产物落盘（manifest/model/history）与 Web 侧训练状态展示（只读，不提供“提交训练任务”按钮）。
- C（调度断链修复）：✅ migration shim 已落地为模块，且最小导入闭环验证通过。

## 已完成（本轮）

- P0（高价值/高必要性）：✅ 调度器自动产证据（离线回放补齐 + 周对照报告落盘）
  - 调度器任务：`stock_selection_moe_weekly_compare` → `DataUpdateTaskType.STOCK_SELECTION_MOE_WEEKLY_COMPARE`
  - 行为：离线回放补齐 `runtime_data/stock_selection_history/*`（可选写 moe_shadow_history），然后生成
    `runtime_data/stock_selection_moe_weekly_compare_last.json`（+ history/）
  - 风险控制：facts-only + offline；不改变生产交易行为；证据不足时记录原因并跳过重试，避免重试风暴。

- P1（中价值/中必要性）：✅ 选择方案 B（Web 只读）并完成落地
  - 移除：Universe 页“构建/刷新”按钮；周对照页“提交训练任务”按钮。
  - 约束：Web 不再兜底启动调度器；写入型动作收敛到 DataUpdateScheduler（定时/运维触发）。

## 剩余未完成（以赚钱为目标的必要性评估）

- P2（低必要性，建议后置）：RL 训练本体与收益闭环
  - 现状：已修复 legacy import surface（shim）；RL 是否增益仍缺证据。
  - 建议：先把 supervised + 周对照/深度回测证据跑稳定，再决定是否投 RL。

## 业务目标（为什么要做）

- 目标不是“选出固定数量”，而是让系统具备：
  - **过滤垃圾股**（完整模式股票池过滤）→ 降噪；
  - **可对照验证**（shadow 周对照 + 深度回测）→ 证明/证伪收益；
  - **可进化**（至少先落地 supervised baseline；RL 断链修复为后续铺路）。

## 范围（A-C）

- A（低风险，展示层 | ✅ 已落地）：Web 展示“最后一次 full 模式股票池规模/时间/过滤摘要”、以及“MoE shadow 周对照报告”的**人类可读摘要 + 原始事实**。
- B（中风险，训练/策略消费 | ✅ 已落地）：确保 supervised baseline 的**产出路径/命名/消费路径一致**；Web 侧仅做训练状态展示（只读），写入型触发动作仅允许由调度器/运维执行。
- C（高风险，调度断链修复 | ✅ 已落地）：migration shim 已落地为模块，保证调度器导入面与最小验证闭环可用；并记录移除窗口。

## 关键落盘事实（SSOT / runtime）

- Universe / 股票池元数据（运行态事实）：
  - `runtime_data/stock_pool_last.json`
- 候选预收敛（运行态事实）：
  - `runtime_data/candidate_symbols_by_trader.json`（+ `runtime_data/candidate_history/*`）
- 选股结果（运行态事实）：
  - `runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
- MoE shadow 周对照报告（运行态事实）：
  - `runtime_data/stock_selection_moe_weekly_compare_last.json`（+ `runtime_data/stock_selection_moe_weekly_compare_history/*`）
- 监督学习 baseline manifest（运行态事实）：
  - `runtime_data/stock_selection_supervised/*_supervised_manifest__*.json`
- MoE/监督学习训练历史（运行态事实）：
  - `runtime_data/moe_training_history.json`
- 监督学习 baseline 模型文件（模型工件）：
  - `models/stock_selection_supervised/{trader_type}__{job_id}.pkl`

## 完整模式“产空”根因与修复（2026-01-05）

- 现象（可复现）：full 模式下 `runtime_data/stock_selection_history/*_stock_selection_by_trader.json` 出现 `selected_symbols=[]`（四类 trader 全空）。
- 根因（字段缺口导致“硬门槛全失败”）：
  - `strategies/stock_selector_moe.py` 的 stable/trend/explorer 路径依赖 `FundamentalAnalyzer.comprehensive_analysis` 的成长/盈利/健康等维度。
  - 但当前本地 SSOT 仅有 `daily_basic` 日频快照：`trad_data/unified/raw/stock/fundamental/daily/{YYYYMMDD}_fundamental.csv`，只覆盖估值/市值/股息等子集。
  - `FundamentalAnalyzer` 综合分析链路中静态引用的关键字段合计 **25 个**；`daily_basic` 原始快照仅直接覆盖其中 **2 个（pe/pb）**，其余 **23 个缺失**（如 `roe/debt_ratio/current_ratio/cash_ratio/revenue_growth/profit_growth/...`）。
- 澄清（避免误读“25 个字段”）：
  - 你印象里的“完整模式过滤字段 5–8 个”指的是 **Universe 的垃圾股过滤（`trad_data.stock_pool_manager.StockPoolManager` full 模式）**，不是 `FundamentalAnalyzer.comprehensive_analysis` 的财报综合分析字段。
  - 这两条链路的职责不同：
    - Universe（StockPoolManager）：只负责“过滤明显不可交易/风险票”，字段应当少且本地稳定覆盖；
    - StockSelector：在 Universe 内给不同 trader 做候选评分/排序，可能需要更丰富的数据（但仍必须遵守本地 SSOT 覆盖与降级规则）。
  - Universe(full) 的真实生效维度可直接看运行态事实：`runtime_data/stock_pool_last.json` 的 `filter_removed_counts/filter_skipped/local_feature_coverage_ratio`。
- Universe(full) 的字段清单（当前真实可用，离线）：
  - `st_filter`：来自 `stock_basic` 的 `name`（或 `is_st`），用于过滤 `ST/*ST`。
  - `local_market_features`（派生）：来自本地 date snapshot
    - `stock_daily/daily/<YYYYMMDD>_stock_daily.csv`：`close/amount`
    - `share_capital/daily/<YYYYMMDD>_share_capital.csv`：`float_market_value`
  - `float_cap_filter`：使用派生字段 `float_mv_billion`（`float_market_value / 10000`，单位：亿元）。
  - `avg_amount_filter`：使用派生字段 `avg_amount_60d`（近 60 个交易日 `amount` 均值；窗口由 `_compute_local_market_features(window_trade_days)` 控制）。
  - `price_filter`：使用派生字段 `close_latest`（最近交易日收盘价）。
  - `loss_filter`：当前无本地财报 SSOT，按离线策略跳过（见 `filter_skipped.loss_filter`）。
  - `delisting_risk_filter`：当前 `stock_basic_20260104.csv` 缺 `delist_date`，按离线策略跳过（见 `filter_skipped.delisting_risk_filter`）。
- 修复策略（降级方案 B，禁止造假）：
  - 在 `StockSelector._fundamental_filter(...)` 增加 `daily_basic` 分支：当未注入 `tushare_loader` 时，以本地 `daily_basic` 快照构造“可解释的简化评分/评级”，并显式标记 `data_mode=daily_basic`。
  - stable/trend/opportunistic 三条规则链路在 `daily_basic` 模式下取消对“成长/健康”字段的硬门槛，改用：
    - `daily_basic` 可得字段（`pe/pb/ps/dv_ttm` 等）
    - 本地日线 date snapshot 派生特征（`avg_amount_60d/return_20d/volatility_20d/close_latest`）
    - 既有技术指标确认（RSI/MACD/MA 趋势）
  - 每次选股都落盘 `diagnostics`（含 `fundamental_data_mode`），保证可回放/可审计。

## Anti-Split（反脑裂调研）

- 检索关键词（≤10）：
  - `UnifiedSymbolService`
  - `lightweight_mode`（已移除：历史关键词）
  - `stock_pool_last.json`
  - `stock_selection_moe_weekly_compare`
  - `stock_selection_history`
  - `MOE_TRAINING`
  - `moe_training_runtime`
  - `rl_training_scheduler`
  - `training_schedule_status_service`
  - `training_schedule.json`
- 关键命中摘要（≤10）：
  - `zservices/jobs/data_update_scheduler/scheduler_stock_selection.py`：生产选股入口，优先 full universe。
  - `zservices/data/unified_symbol_service.py`：full/lightweight universe 获取与回退策略。
  - `trad_data/stock_pool_manager.py`：写 `runtime_data/stock_pool_{mode}_last.json` 元数据（Web 只读展示用）。
  - `zservices/trading/stock_selection_moe_weekly_compare_service.py`：周对照报告 SSOT 生成与落盘。
  - `zui/pages/stock_selection_moe_weekly_compare_page.py`：周对照报告 Web 展示入口（只读：人类可读摘要 + 原始事实）。
  - `zservices/training/moe_training_runtime.py`：MoE 训练任务入口，同时产出 supervised baseline 模型。
  - `strategies/stock_selector_moe.py`：监督学习模型加载与降级逻辑（无模型则回退规则）。
  - `zservices/jobs/data_update_scheduler/scheduler_training_mixin.py`：依赖 `zservices.ai.rl_training_scheduler`（migration shim 已落地，用于恢复 legacy import surface）。
  - `zservices/jobs/data_update_scheduler/scheduler_core_mixin.py`：依赖 `zservices.training.training_schedule_status_service`（migration shim 已落地，用于恢复 legacy import surface）。

## Migration Shim 清单（必须记录）

- `zservices/ai/rl_training_scheduler.py`
  - 目的：恢复 `scheduler_training_mixin` 的 legacy import surface，避免调度器导入失败。
  - 内容约束：薄 shim（re-export/简单委托），不新增业务训练规则，不静默吞错。
  - 移除窗口：当 RL training runtime 有 canonical 实现并有最小验证闭环后移除。
  - 验证命令：见“最小验证清单”。
- `zservices/training/training_schedule_status_service.py`
  - 目的：提供 `load_training_schedule()` 读取 `config/training_schedule.json` 的统一入口；缺文件返回空，避免误触发。
  - 移除窗口：当调度器改为直接依赖 SSOT 配置模块（或已有同名实现）后移除。

## 最小验证清单（容器内）

- 语法（无产物）：
  - 按 Agents.md 的“无产物语法检查”命令执行。
- 导入闭环（验证断链修复）：
  - `docker compose exec -T app sh -lc "python -c 'from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin; print(\"import ok\")'"`
  - `docker compose exec -T app sh -lc "python -c 'from zservices.training.training_schedule_status_service import load_training_schedule; print(load_training_schedule())'"`
- A（展示）人工验证：
  - Web：`基础股票池（Universe）` 页面顶部能展示 `stock_pool_last.json` 的数量/时间（缺失则显示空态，不猜测）。
  - Web：`选股 MoE shadow 周对照` 页面展示摘要（缺失则空态），原始 JSON 放在折叠面板。
- B（训练）人工验证（有历史事实时）：
  - 调度器/运维：触发一次 `MOE_TRAINING` 后，`models/stock_selection_supervised/` 出现 `*.pkl`。
  - 选股：`strategies/stock_selector_moe.py` 在 supervised_enabled=true 且模型存在时走 supervised 路径；无模型则回退规则并有日志说明。

- 选项1（最快出证据）：离线回放补齐近 90 天历史事实（不等实盘）
  - 目的：快速补齐 `runtime_data/stock_selection_history/*`，让 supervised baseline 与 MoE 周对照能立刻产出结果。
  - SSOT 输出：
    - `runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
    - `runtime_data/stock_selection_history_replay_last.json`（回放统计 last）
  - 推荐方式（更符合“单入口 + SSOT + Web 只读”）：提交一次调度器证据任务
    - 容器内执行：

      ```sh
      docker compose exec -T app sh -lc "python -c \"from zservices.jobs.data_update_scheduler import ensure_data_update_scheduler_started; from share.types.business.data_types import DataUpdateTaskType; s=ensure_data_update_scheduler_started(wait_seconds=2.0); print(s.create_task(DataUpdateTaskType.STOCK_SELECTION_MOE_WEEKLY_COMPARE, metadata={\"window_calendar_days\": 90, \"include_moe_shadow\": True, \"overwrite\": False, \"recompute\": False, \"trigger_source\": \"ops\"}))\""
      ```
  - 说明：
    - 回放阶段默认不触发网络下载；本地数据缺失会体现在 replay/report 的统计里（fail-fast，不静默兜底）。
    - 训练（MOE_TRAINING）仍由 `training_schedule_runner`（或运维）触发，本页不提供按钮触发。
