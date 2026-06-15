"""
文件路径：zservices/preflight/formal_fallback_inventory_service.py
文件名：formal_fallback_inventory_service.py
文件职责：
- 只读盘点正式生产链中的 fallback / 降级面；
- 同时扫描源码线索与当前 runtime/交易计划产物中的实际触发情况；
- 输出退役优先级建议，不改变订单、仓位、账户、模型或正式 latest/manifest。
"""

from __future__ import annotations

import json
import re
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "formal_fallback_inventory_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "formal_fallback_inventory_history"

DEFAULT_SCAN_ROOTS: tuple[str, ...] = (
    "zservices/trading",
    "zservices/training",
    "zservices/sector",
    "zservices/preflight",
    "zservices/accounting",
    "zservices/jobs/data_update_scheduler",
    "zservices/data",
    "strategies",
    "share",
    "tools",
)

_EXCLUDE_DIR_NAMES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "reports",
    "runtime_data",
    "temp",
}

_SURFACES: tuple[dict[str, Any], ...] = (
    {
        "surface_id": "order_signal_meta_budget_fallback",
        "title": "订单层信号预算兜底",
        "category": "orders_and_seat_budget",
        "production_layer": "trading_plan_order_builder",
        "formal_behavior_impact": "orders",
        "business_harm": "high",
        "retirement_priority": "P0_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "订单层 signal meta 预算兜底源码已退役；预算必须来自 live seat budget / seat_state_snapshot。",
        "retirement_condition": "源码扫描无生产引用；若历史计划产物仍出现该字符串，按旧产物污染处理，不恢复兜底。",
        "patterns": (r"signal_meta_budget_fallback", r"seat_budget_signal_fallback_count"),
    },
    {
        "surface_id": "seat_ledger_named_seat_budget_limit_fallback",
        "title": "命名席位账本缺预算限制兜底",
        "category": "orders_and_seat_budget",
        "production_layer": "trading_plan_generate_plan_inputs",
        "formal_behavior_impact": "orders",
        "business_harm": "high",
        "retirement_priority": "P0_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "命名席位缺预算限制兜底源码已退役；正式计划输入必须消费 seat ledger 的命名席位预算事实。",
        "retirement_condition": "源码扫描无生产引用；若历史计划产物仍出现该 constraint，按旧产物污染处理，不恢复兜底。",
        "patterns": (r"seat_ledger_named_seat_missing_budget_limit_fallback",),
    },
    {
        "surface_id": "selector_legacy_traditional_fallback_lane",
        "title": "正式 LGBM 选股失败后回旧规则选股",
        "category": "stock_selection",
        "production_layer": "StockSelector",
        "formal_behavior_impact": "selection",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "正式选股主链不可用时显式失败，推动修 registry/模型/数据；旧规则回退入口已移除。",
        "retirement_condition": "源码已改为 fail-fast；后续验收重点是确保正式 LGBM registry、模型、as_of_date、data_manager 和 stock pool 持续可用。",
        "patterns": (r"legacy_traditional_fallback_lane", r"legacy_fallback_active"),
    },
    {
        "surface_id": "account_epoch_cold_start_seed",
        "title": "账户 reset 后初始状态 seed",
        "category": "accounting",
        "production_layer": "paper_trading/account_snapshot",
        "formal_behavior_impact": "account_config",
        "business_harm": "not_fallback",
        "retirement_priority": "KEEP_RESET_SEED",
        "current_policy": "not_fallback_reset_seed",
        "recommendation": "保留 reset 当日 20 万现金、0 持股的初始状态事实；它不是替代业务结果，后续日期仍必须等待真实 replay / 正式工作流。",
        "retirement_condition": "不退役 reset seed；只禁止把 reset seed 延用到 reset 后续交易日或伪装成历史 replay。",
        "patterns": (r"paper_window_too_short_after_epoch_reset", r"account_seed_source", r"formal_account_epoch_initial_state"),
    },
    {
        "surface_id": "rl_serving_rule_fallback_blocked",
        "title": "RL serving 失败阻断旧规则回退",
        "category": "rl_serving",
        "production_layer": "trader_rl_serving",
        "formal_behavior_impact": "selection",
        "business_harm": "protective",
        "retirement_priority": "KEEP_FAIL_CLOSED",
        "current_policy": "keep_fail_closed",
        "recommendation": "保留 fallback_blocked=true；这是防止旧规则静默回流的保护性失败。",
        "retirement_condition": "不退役；只可加强错误可观测性。",
        "patterns": (r"fallback_blocked", r"decision_source.*rl_error"),
    },
    {
        "surface_id": "stock_basic_future_snapshot_fallback",
        "title": "stock_basic 近未来版本快照兜底",
        "category": "data_quality",
        "production_layer": "stock_basic_snapshot",
        "formal_behavior_impact": "selection_features",
        "business_harm": "medium",
        "retirement_priority": "P2_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "正式推理、训练和账户暴露只读 <= as_of_date 的 stock_basic 快照；未来快照兼容入口已移除。",
        "retirement_condition": "源码已删除 allow_future_fallback 分支；后续缺历史快照时应修数据更新，而不是读取未来版本。",
        "patterns": (r"nearest_future_global_versioned_snapshot", r"allow_future_fallback"),
    },
    {
        "surface_id": "style_fit_missing_degraded_ranker_result_retained",
        "title": "style_fit 证据缺失时保留 LGBM 排序",
        "category": "stock_selection",
        "production_layer": "stock_selector_lgbm_ranker",
        "formal_behavior_impact": "selection_ranking",
        "business_harm": "medium",
        "retirement_priority": "P2_retired_fail_fast",
        "current_policy": "formal_fail_fast",
        "recommendation": "正式 blend 权重 >0 时必须保证 shadow artifact 与逐票预测可用；缺失时阻断选股评分。",
        "retirement_condition": "已改为明确 error；后续验收重点是自动维护 style_fit shadow，避免正式链因缺产物失败。",
        "patterns": (r"style_fit_missing_fail_fast_for_formal_blend", r"style_fit_shadow_model_missing_for_formal_blend"),
    },
    {
        "surface_id": "position_sizing_candidate_safe_fallback",
        "title": "PositionSizing 候选模式未放行时回正式安全模式",
        "category": "position_sizing",
        "production_layer": "position_sizing",
        "formal_behavior_impact": "position_size",
        "business_harm": "low",
        "retirement_priority": "P2_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "候选 sizing 模式未放行时返回原信号并写 blocked 诊断，不再自动改用 kelly_cap_only / market_regime_position_overlay_v1 生成替代业务结果。",
        "retirement_condition": "源码已删除 candidate_mode_safe_fallback 分支；后续候选模式要么显式放行，要么明确 blocked。",
        "patterns": (r"candidate_mode_safe_fallback", r"candidate_mode_blocked_formal_mainline_default"),
    },
    {
        "surface_id": "rebalance_scheduler_candidate_safe_fallback",
        "title": "RebalanceScheduler 候选模式未放行时回 static_urgency_v1",
        "category": "rebalance_scheduler",
        "production_layer": "rebalance_scheduler",
        "formal_behavior_impact": "order_timing",
        "business_harm": "low",
        "retirement_priority": "P2_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "正式默认 static_urgency_v1 是基线路径；候选 successor 未放行或缺字段时返回原信号并写 blocked，不再伪装成 static fallback 业务结果。",
        "retirement_condition": "源码已删除 candidate safe fallback；静态默认来源改名为 static_urgency_v1_baseline。",
        "patterns": (r"fallback_to_static_urgency_v1", r"static_urgency_v1_fallback"),
    },
    {
        "surface_id": "rebalance_scheduler_policy_entry_strength_fallback",
        "title": "RebalanceScheduler 买入强度缺 policy_entry_score 时读 confidence/signal_strength/default",
        "category": "rebalance_scheduler",
        "production_layer": "rebalance_scheduler",
        "formal_behavior_impact": "order_timing",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "正式 static_urgency_v1 买入/加仓只允许读取 policy_entry_score；缺失或非法时该标的不推进并写 blocked。",
        "retirement_condition": "源码已删除 policy_entry_fallback_read_source/default_full_urgency 路径；后续缺 policy_entry_score 应修上游信号供给。",
        "patterns": (r"policy_entry_fallback_read_source", r"default_full_urgency"),
    },
    {
        "surface_id": "trading_calendar_workday_fallback",
        "title": "交易日历工作日兜底",
        "category": "data_quality",
        "production_layer": "calendar_service",
        "formal_behavior_impact": "data_window",
        "business_harm": "medium",
        "retirement_priority": "P2_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "生产日历服务只读本地 SSOT；覆盖不足时返回明确错误，不再生成工作日兜底。",
        "retirement_condition": "源码中的工作日兜底生成方法和枚举已移除；保留上游对历史来源字符串的防御识别。",
        "patterns": (r"_get_workday_fallback", r"WORKDAY_FALLBACK"),
    },
    {
        "surface_id": "stock_daily_gap_repair_calendar_local_index_fallback",
        "title": "stock_daily 近期缺口修复缺交易日历时从本地 index_daily 反推交易日",
        "category": "data_quality",
        "production_layer": "stock_daily_gap_repair",
        "formal_behavior_impact": "data_gap_repair_window",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "近期数据缺口修复必须依赖正式交易日历；calendar 空或异常时应 failed，不得用 index_daily 反推交易日继续修复。",
        "retirement_condition": (
            "源码扫描无 calendar_fallback=derive_from_local_index_daily；"
            "repair_recent_stock_daily_snapshot_gaps 在 calendar 不可用时返回 failed。"
        ),
        "patterns": (
            r'calendar_fallback"\]\s*=\s*"derive_from_local_index_daily"',
            r"Local-only fallback: derive trading days from index_daily snapshots",
        ),
    },
    {
        "surface_id": "local_market_data_preflight_calendar_index_daily_fallback",
        "title": "本地行情覆盖预检缺交易日历时从 index_daily 反推交易窗口",
        "category": "data_quality",
        "production_layer": "local_market_data_preflight",
        "formal_behavior_impact": "data_window",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "本地行情覆盖预检和覆盖报告必须使用 trading_calendar.csv；缺正式交易日历时显式失败，不得用 000300.SH index_daily 推断开市日窗口。",
        "retirement_condition": "源码扫描无 _read_local_index_daily_open_dates；窗口解析缺 trading_calendar.csv 时抛出 local_trading_calendar_unavailable。",
        "patterns": (
            r"_read_local_index_daily_open_dates",
            r"fallback to raw/index/daily/000300\.SH_daily\.csv",
        ),
    },
    {
        "surface_id": "unified_symbol_placeholder_fallback",
        "title": "股票池占位符 fallback",
        "category": "data_quality",
        "production_layer": "unified_symbol_service",
        "formal_behavior_impact": "selection_universe",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "正式选股遇到股票池缺失或字段缺失必须返回 error，不再返回 4 个示例股票。",
        "retirement_condition": "源码已删除 _build_fallback_stock_symbols 与 allow_fallback_symbols；后续缺股票池时应修 StockPoolManager / 数据源。",
        "patterns": (r"_build_fallback_stock_symbols", r"allow_fallback_symbols"),
    },
    {
        "surface_id": "rl_promotion_degraded_read_metrics",
        "title": "RL 晋级评估 degraded_read 指标",
        "category": "model_governance",
        "production_layer": "rl_incumbent_registry",
        "formal_behavior_impact": "model_promotion",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_current_epoch",
        "current_policy": "retired_current_epoch_missing_on_weak_evidence",
        "recommendation": "当前新纪元 registry 为空且不含 degraded_read；后续晋级缺 after-fee 证据时必须输出 missing，不得用 profitability_mean 降级替代。",
        "retirement_condition": "当前 registry 不含 degraded_read；inventory 只扫描当前 registry，不再把无关研究/诊断 degraded_read 字符串计入正式晋级 fallback。",
        "patterns": (r"profitability_mean_degraded_read",),
    },
    {
        "surface_id": "score_return_input_plan_root_fallback",
        "title": "Score→Return 缺 history 计划根时读取输入 plan_root",
        "category": "calibration",
        "production_layer": "score_return_calibration",
        "formal_behavior_impact": "governed_evidence",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "Score→Return governed 样本只能消费 offline-eval history 绑定的 official-like 计划根；输入 plan_root 只保留为留痕，不再作为缺证据回退。",
        "retirement_condition": "源码扫描无 prefer_governed_safe_history_plan_root_then_input_fallback / fallback_plan_root / input_fallback 生产引用；缺 history 计划根时应显式 missing。",
        "patterns": (
            r"prefer_governed_safe_history_plan_root_then_input_fallback",
            r"fallback_plan_root",
            r"input_fallback",
        ),
    },
    {
        "surface_id": "inverse_vol_equal_weight_fallback",
        "title": "inverse-vol 缺波动率证据时合成等权重",
        "category": "position_sizing",
        "production_layer": "governed_inverse_vol_position_sizing",
        "formal_behavior_impact": "governed_artifacts",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "governed inverse-vol 缺任一基线标的波动率证据时应 blocked，不再生成 equal-weight 替代仓位结果。",
        "retirement_condition": "源码扫描无 inverse-vol equal_weight_fallback；缺证据时治理产物写 blocked_missing_volatility。",
        "patterns": (
            r"Step 2: inverse-vol weights if available; otherwise fallback to equal weights",
            r"Equal-weight fallback across baseline symbols",
            r'diag\["vol_mode"\]\s*=\s*"equal_weight_fallback"',
        ),
    },
    {
        "surface_id": "market_env_training_prediction_fallback",
        "title": "RL 训练侧 MarketEnv 模型缺失时调用规则预测 fallback",
        "category": "model_governance",
        "production_layer": "rl_training_market_env_features",
        "formal_behavior_impact": "training_features",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "RL 训练侧 MarketEnv 特征必须来自 active 模型或显式缺失默认特征；不得调用规则 fallback prediction 伪造模型输出。",
        "retirement_condition": "源码扫描无 _fallback_prediction 调用；缺 active 模型时应修模型/registry/daily facts，而不是生成规则替代预测。",
        "patterns": (r"_fallback_prediction",),
    },
    {
        "surface_id": "trading_policy_cash_ratio_fallback",
        "title": "TradingPolicy 缺现金事实时用 1-当前仓位反推现金",
        "category": "trading_policy",
        "production_layer": "trading_policy_idle_cash_deployment",
        "formal_behavior_impact": "position_size",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "idle cash deployment 只能使用 portfolio.cash / total_value 事实；缺现金事实时不放大买入预算。",
        "retirement_condition": "源码扫描无 fallback_one_minus_current_gross_exposure；缺现金事实时写 portfolio_cash_missing_no_idle_cash_deployment。",
        "patterns": (r"fallback_one_minus_current_gross_exposure",),
    },
    {
        "surface_id": "local_data_coverage_empty_symbols_sentinel_fallback",
        "title": "本地行情覆盖预检空股票池时检查 sentinel 标的",
        "category": "data_quality",
        "production_layer": "local_market_data_preflight",
        "formal_behavior_impact": "data_window",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "本地行情覆盖预检必须收到真实 symbols；空股票池应 fail-fast，不得用 000001.SZ 代表整体覆盖。",
        "retirement_condition": "源码扫描无 symbol_fallback=sentinel(000001.SZ)；调用方空股票池时应修上游选股/候选供给。",
        "patterns": (r"sentinel\(000001\.SZ\)", r"symbol_fallback"),
    },
    {
        "surface_id": "risk_manager_stop_take_terminal_defaults",
        "title": "RiskManager 缺止损止盈阈值时使用终端默认值",
        "category": "risk",
        "production_layer": "risk_manager",
        "formal_behavior_impact": "orders",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "止损/止盈动作只能来自显式阈值配置；缺失或非法时缺失侧保持 hold 并写日志，不再使用 6%/15% 默认值触发动作。",
        "retirement_condition": "源码扫描无 terminal fallback 标记和 0.06/0.15 默认阈值分支；缺阈值时应修配置或风险参数注入。",
        "patterns": (
            r"used_stop_loss_terminal_fallback",
            r"used_take_profit_terminal_fallback",
            r"止损止盈阈值缺失，已触发最终兜底默认值",
        ),
    },
    {
        "surface_id": "stock_selector_market_env_score_fallback",
        "title": "StockSelector 缺 MarketEnvJudge 时构造中性市场环境分数",
        "category": "stock_selection",
        "production_layer": "stock_selector",
        "formal_behavior_impact": "selection",
        "business_harm": "medium",
        "retirement_priority": "P2_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "显式传统选股缺 MarketEnvJudge 时应失败；未引用的中性 market_env fallback 死代码已删除。",
        "retirement_condition": "源码扫描无 _build_market_env_score_fallback；后续缺 MarketEnvJudge 应修 DI/调用入口。",
        "patterns": (r"_build_market_env_score_fallback",),
    },
    {
        "surface_id": "held_action_replay_equal_cash_fallback",
        "title": "held-action replay 缺正式席位现金种子时平均分现金",
        "category": "research_replay",
        "production_layer": "held_action_replay_sandbox",
        "formal_behavior_impact": "account_cash",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "held-action replay 的研究沙盒必须复用正式席位现金种子；缺现金种子应 fail-fast，不得平均分现金生成替代账户结果。",
        "retirement_condition": "源码扫描无 equal_cash_fallback_v1；缺正式席位现金种子时抛出 formal_named_seat_cash_seed_missing_for_held_action_replay。",
        "patterns": (r"equal_cash_fallback_v1",),
    },
    {
        "surface_id": "held_action_replay_owner_legacy_unassigned_fallback",
        "title": "held-action replay 缺 owner 时落 LEGACY_UNASSIGNED_SEAT/default",
        "category": "research_replay",
        "production_layer": "held_action_replay_sandbox",
        "formal_behavior_impact": "seat_attribution",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "持仓 owner 必须是正式命名席位；缺失、default 或非正式席位应 fail-fast，不得归到历史未分配席位。",
        "retirement_condition": "源码扫描无 legacy-unassigned owner fallback 标记；缺 owner 时抛出 held_action_replay_owner_trader_missing/default_not_allowed/not_formal_named_seat。",
        "patterns": (
            r"missing_owner_fallback_to_legacy_unassigned",
            r"default_owner_fallback_to_legacy_unassigned",
            r"owner_full_cash_fallback_v1",
        ),
    },
    {
        "surface_id": "max_position_size_research_account_cash_fallback",
        "title": "max_position_size 研究账户缺正式席位现金种子时合成账户现金",
        "category": "research_compare",
        "production_layer": "max_position_size_offline_compare",
        "formal_behavior_impact": "account_cash",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "max_position_size 离线对照的研究账户也必须复用正式席位现金种子；缺正式席位或现金种子应 fail-fast。",
        "retirement_condition": "源码扫描无 equal_cash_fallback_v1 / default seat cash fallback；缺正式席位现金种子时抛出 formal_named_seat_cash_seed_missing_for_max_position_size_compare。",
        "patterns": (
            r"equal_cash_fallback_v1",
            r'seat_cash_by_id\s*=\s*\{"default"',
            r'reserved_cash_by_id\s*=\s*\{"default"',
            r'deployable_cash_by_id\s*=\s*\{"default"',
        ),
    },
    {
        "surface_id": "team_account_exposure_sector_member_latest_fallback",
        "title": "团队账户暴露缺指定日期板块成员时读取 latest",
        "category": "data_quality",
        "production_layer": "team_account_exposure",
        "formal_behavior_impact": "theme_exposure",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "团队账户主题暴露必须使用指定 as_of_date 的板块成员快照；缺当日快照应 missing，不得读取 latest 替代。",
        "retirement_condition": "源码扫描无 load_sector_member(date=None) / load_member_latest_error / fallback_used 标记；缺指定日期板块成员时 theme_exposure.status=missing。",
        "patterns": (
            r"load_sector_member\(date=None\)",
            r"load_member_latest_error",
            r'diag\["fallback_used"\]\s*=\s*True',
        ),
    },
    {
        "surface_id": "supervised_evaluator_zero_prediction_fallback",
        "title": "监督学习增强评估预测异常时使用零预测",
        "category": "research_evaluation",
        "production_layer": "ai_trader_supervised_evaluator",
        "formal_behavior_impact": "evaluation_metrics",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "研究评估必须基于模型真实预测；预测结果不可数值化时应 success=false，不得用零数组继续计算指标。",
        "retirement_condition": "源码扫描无 np.zeros 预测回退和“零填充的预测作为回退”；预测不可转换时返回显式失败结果。",
        "patterns": (
            r"使用零填充的预测作为回退",
            r"predictions\s*=\s*np\.zeros",
        ),
    },
    {
        "surface_id": "ai_base_trader_degraded_model_selection_fallback",
        "title": "AIBaseTrader 缺 fitness 证据或选择异常时退化选择候选模型",
        "category": "research_evaluation",
        "production_layer": "ai_trader_model_selection",
        "formal_behavior_impact": "model_selection",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "多候选模型选择必须基于 fitness_status=ok 的证据；全部缺证据或选择异常时应不选模型并显式 blocked/failed。",
        "retirement_condition": "源码扫描无 degraded_composite_score_when_fitness_evidence_missing / degraded_first_candidate_when_selection_error；缺证据时返回 blocked_missing_fitness_evidence。",
        "patterns": (
            r"degraded_composite_score_when_fitness_evidence_missing",
            r"degraded_first_candidate_when_selection_error",
        ),
    },
    {
        "surface_id": "sector_feature_provider_member_snapshot_time_fallback",
        "title": "SectorFeatureProvider 缺成员快照时读取 latest 或未来最早快照",
        "category": "research_feature",
        "production_layer": "sector_feature_provider",
        "formal_behavior_impact": "training_features",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "板块成员特征必须使用请求日可覆盖的成员快照；缺覆盖时应显式 missing，不得读取 latest 或未来最早快照。",
        "retirement_condition": "源码扫描无 latest/earliest member snapshot fail-open 标记；缺覆盖时写 member_snapshot_missing_reason。",
        "patterns": (
            r"load_sector_member\(latest\) failed",
            r"_member_snapshot_fallback_used\s*=\s*True",
            r"_member_snapshot_earliest_anchor_used\s*=\s*True",
            r"earliest_anchor_or_fail_open_to_latest_if_missing",
        ),
    },
    {
        "surface_id": "arbitration_weights_equal_weight_fallback",
        "title": "仲裁权重缺 offline/carry-forward 证据时等权融合",
        "category": "team_gate",
        "production_layer": "trading_plan_arbitration_weights",
        "formal_behavior_impact": "team_signal_fusion",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "启用 offline_eval 权重时，缺当前证据且无未过期 carry-forward 权重应 fail-fast；不得等权融合生成看似正常的 team/default 计划。",
        "retirement_condition": "源码扫描无 equal_weight_fallback / equal_weight_due_to_expired_weights；缺权重时 diagnostics.mode=blocked_missing_arbitration_weights。",
        "patterns": (
            r"equal_weight_fallback",
            r"equal_weight_due_to_expired_weights",
        ),
    },
    {
        "surface_id": "volatility_evidence_annualization_252_fallback",
        "title": "波动率证据缺交易日历时使用 252 年化",
        "category": "position_sizing",
        "production_layer": "local_volatility_evidence",
        "formal_behavior_impact": "volatility_and_inverse_vol",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "年化波动率必须使用本地交易日历证据；缺交易日历时应 blocked，不得用 252 继续生成年化波动率。",
        "retirement_condition": "源码扫描无 fallback_trading_days_per_year；缺交易日历时 volatility evidence status=blocked。",
        "patterns": (
            r'out\["annualization"\]\["fallback_trading_days_per_year"\]',
        ),
    },
    {
        "surface_id": "position_sizing_multi_index_compat_floor_fallback",
        "title": "仓位 sizing 缺 multi-index 四档证据时用兼容 risk floor 合成 cap",
        "category": "position_sizing",
        "production_layer": "market_regime_position_overlay",
        "formal_behavior_impact": "position_cap",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "market-regime 四档仓位 cap 必须来自完整 multi-index 证据；缺三指数覆盖时应 degraded/shadow，不得用单指数 risk floor 合成四档 cap。",
        "retirement_condition": (
            "源码扫描无 fallback_compat_floor / multi_index_unavailable_fallback_to_compat_floor；"
            "缺 multi-index 时 position_cap_4_state_read.status=blocked_multi_index_unavailable。"
        ),
        "patterns": (
            r"fallback_compat_floor",
            r"multi_index_unavailable_fallback_to_compat_floor",
        ),
    },
    {
        "surface_id": "plan_input_seat_state_snapshot_ledger_only_fallback",
        "title": "缺 team seat budget 时从 seat ledger 合成 seat_state_snapshot",
        "category": "account_state",
        "production_layer": "trading_plan_inputs",
        "formal_behavior_impact": "seat_budget_and_order_budget",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "seat_state_snapshot 必须来自 team_seat_budget + seat_ledger 的一致证据；缺预算时不应从账本合成 approved_buying_power。",
        "retirement_condition": "源码扫描无 seat_ledger_only_fallback / seat_state_snapshot_fallback_from_ledger；缺 team_seat_budget 时不注入 seat_state_snapshot。",
        "patterns": (
            r"seat_ledger_only_fallback",
            r"seat_state_snapshot_fallback_from_ledger",
        ),
    },
    {
        "surface_id": "account_snapshot_paper_history_latest_leq_fallback",
        "title": "账户快照缺请求日 paper row 时复用最近小于等于 as_of_date 的旧账户状态",
        "category": "account_state",
        "production_layer": "account_snapshot",
        "formal_behavior_impact": "cash_positions_and_seat_budget",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "paper_trading_last 只能提供精确 as_of_date 的账户状态；缺请求日时应转 ledger SSOT 或 no_data，不得把旧现金/持仓写成新日期账户快照。",
        "retirement_condition": "源码扫描无 latest <= as_of_date / fallback to latest <= as_of_date；请求日缺 paper row 时返回 no_data 或 ledger-derived snapshot。",
        "patterns": (
            r"latest <= as_of_date",
            r"fallback to latest <= as_of_date",
        ),
    },
    {
        "surface_id": "offline_eval_requested_window_end_latest_leq_fallback",
        "title": "离线评估指定 window_end 缺计划目录时改读最近旧计划",
        "category": "research_evaluation",
        "production_layer": "trading_plan_offline_evaluation_report",
        "formal_behavior_impact": "evaluation_window",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "调用方显式指定 window_end 时必须精确存在该计划目录；缺失时抛错，不得改读最近小于等于请求日的旧计划生成评估报告。",
        "retirement_condition": "源码扫描无 fallback_to_latest_available_leq；显式 window_end 缺目录时抛出 requested window_end plan day missing。",
        "patterns": (
            r"fallback_to_latest_available_leq",
        ),
    },
    {
        "surface_id": "offline_eval_calendar_directory_days_fallback",
        "title": "离线评估缺交易日历时用计划目录名推断评估窗口",
        "category": "research_evaluation",
        "production_layer": "trading_plan_offline_evaluation_report",
        "formal_behavior_impact": "evaluation_window",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "离线评估和纸面交易报告必须消费正式交易日历；calendar 不可用或返回空时应显式失败/no_data，不得用 plan day 目录名继续生成评估窗口。",
        "retirement_condition": "源码扫描无 directory_days / plan_days_fallback / fixed_400d_fallback；缺交易日历时 offline eval 抛错，paper trading last 返回 no_data。",
        "patterns": (
            r"directory_days",
            r"plan_days_fallback",
            r"fixed_400d_fallback",
        ),
    },
    {
        "surface_id": "rl_promotion_missing_window_profitability_zero_fallback",
        "title": "RL 晋级窗口收益缺失时按 0 参与比较",
        "category": "model_promotion",
        "production_layer": "rl_training_promotion_gate",
        "formal_behavior_impact": "model_release_gate",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "RL 晋级窗口收益缺失必须保留为 missing/None，并在带权重窗口比较缺证据时阻断晋级；不得把缺失收益当 0 计算 delta 或评分。",
        "retirement_condition": "源码扫描无 return 0.0, f\"{window_key}_missing\"；带权重窗口缺失时写 hard_failures 并保留 delta=None。",
        "patterns": (
            r"return 0\.0,\s*f\"\{window_key\}_missing\"",
        ),
    },
    {
        "surface_id": "rl_enhanced_episode_collection_empty_success_fallback",
        "title": "RL enhanced 评估缺 episode 证据时空数据成功评估",
        "category": "research_evaluation",
        "production_layer": "ai_trader_rl_enhanced_evaluator",
        "formal_behavior_impact": "evaluation_metrics",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "RL 评估必须基于 env.step 返回的 portfolio_value 证据；缺 gym 或采集异常不得返回空 portfolio_history 并 success=true。",
        "retirement_condition": "源码扫描无缺 gym 直接返回空数据、无采集异常后继续空 DataFrame；采集失败应返回 success=false。",
        "patterns": (
            r"gym未安装，返回空数据",
            r"数据收集失败: \{e\}",
        ),
    },
    {
        "surface_id": "lgbm_training_cost_zero_default_fallback",
        "title": "LGBM 训练成本配置缺失时使用 0 手续费/滑点",
        "category": "model_training",
        "production_layer": "stock_selection_lgbm_training",
        "formal_behavior_impact": "training_labels_and_quality",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "LGBM 训练标签和质量评估必须使用 SSOT 成本假设；读取失败时应 fail-fast，不得用 0 成本继续训练。",
        "retirement_condition": "源码扫描无 runtime_zero_default_degraded_read，且无 LGBM 成本配置异常后 commission/slippage=0.0 分支。",
        "patterns": (
            r"runtime_zero_default_degraded_read",
            r"异常时回退为 0 成本",
        ),
    },
    {
        "surface_id": "optuna_formal_delta_anchor_fallback_delta",
        "title": "Optuna formal_delta_anchor 缺正式 delta 时自行重算 fallback_delta",
        "category": "research_evaluation",
        "production_layer": "optuna_research_objective",
        "formal_behavior_impact": "research_trial_selection",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "Optuna 研究 objective 应复用正式 promotion gate 的 delta；缺正式 delta 时 trial 应失败，不得用 challenger/incumbent 摘要自行重算替代 delta。",
        "retirement_condition": "源码扫描无 fallback_delta objective source；formal_delta_anchor_v1 缺正式 rolling_20d delta 时返回 formal_delta_anchor_missing。",
        "patterns": (
            r"fallback_delta:",
        ),
    },
    {
        "surface_id": "stock_selector_quality_repair_fallback_label_suggestion",
        "title": "选股质量修复把负向旧方案后续实验标成 fallback label suggested command",
        "category": "research_evaluation",
        "production_layer": "stock_selector_quality_repair",
        "formal_behavior_impact": "research_next_action_selection",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "负向旧方案不得输出 fallback label 补救命令；只保留 alternative/research label 假设待复核信息，避免研究链自动换口径伪造修复路径。",
        "retirement_condition": "源码扫描无 fallback_label_* 输出字段、fallback label next_action 或 fallback label suggested command。",
        "patterns": (
            r"fallback_label_",
            r"do_not_adopt_same_preset_run_fallback_label_domain_experiment",
            r"fallback_label_suggested_command",
        ),
    },
    {
        "surface_id": "trader_style_divergence_latest_informative_sample_fallback",
        "title": "Trader 风格差异读板 latest 无票时 fallback 到最近有票样本",
        "category": "ui_readout",
        "production_layer": "fix_jiaqiang_rootcause_readout",
        "formal_behavior_impact": "research_readiness_status",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "latest official 无票或未覆盖全 Trader 时应显示当前不可复核；最近 informative 样本只能作为 historical_reference_only，不得作为 readiness fallback。",
        "retirement_condition": "源码扫描无 fallback_to_latest_informative_sample / wait_next_official_signal_and_use_latest_informative_sample；当前缺证据时写 blocked_latest_official_*。",
        "patterns": (
            r"fallback_to_latest_informative_sample",
            r"wait_next_official_signal_and_use_latest_informative_sample",
        ),
    },
    {
        "surface_id": "rl_incumbent_non_formal_fallback_continue",
        "title": "RL 非 formal 训练继续使用历史 fallback incumbent",
        "category": "model_training",
        "production_layer": "rl_incumbent_continue_guard",
        "formal_behavior_impact": "training_parent_model",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "除明确 diagnostic-only 外，所有训练 lane 都必须从 registry current incumbent 继续，或显式 scratch；不得用 historical fallback_best_eligible 继续训练。",
        "retirement_condition": "源码扫描无 allowed_non_formal_lane / non_formal_schedule_mode 放行；非诊断 fallback incumbent 写 blocked_non_diagnostic_lane。",
        "patterns": (
            r"allowed_non_formal_lane",
            r"non_formal_schedule_mode",
        ),
    },
    {
        "surface_id": "rl_challenger_finish_tmp_batch_scan_fallback",
        "title": "RL challenger watcher 缺有效 result_path 时扫描 tmp batch 猜最终结果",
        "category": "research_tooling",
        "production_layer": "rl_challenger_finish_watcher",
        "formal_behavior_impact": "research_result_attribution",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "watcher 只能使用 report.execution.stdout 明确给出的有效 final 4-trader formal result_path；缺失或指向 child batch 时应等待修正/超时，不得扫描 tmp 目录猜测本次结果。",
        "retirement_condition": "源码扫描无 _find_matching_finished_batch；resolve_batch_path_from_report_payload 对无效或缺失 result_path 返回 None。",
        "patterns": (
            r"_find_matching_finished_batch",
            r"fallback search.*rl_training_batch",
        ),
    },
    {
        "surface_id": "rl_training_fine_pool_broad_map_fallback",
        "title": "RL 训练 fine 候选池缺失或不可加载时改用 broad pool 继续训练",
        "category": "model_training",
        "production_layer": "rl_training_runtime_selection",
        "formal_behavior_impact": "training_sample_distribution",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": (
            "RL 训练 stage2/fine pool 必须来自 candidate snapshot 或复用 selection artifact 的 fine_symbols；"
            "缺失或 OHLCV 不可加载时训练失败，不得把 broad universe 当 fine pool 继续训练。"
        ),
        "retirement_condition": (
            "源码扫描无 selection_artifact_missing_fine_symbols_fallback_to_broad / "
            "no_fine_ohlcv_loaded_fallback_to_broad；失败原因显式为 candidate_pool_missing_or_empty、"
            "selection_artifact_missing_fine_symbols 或 no_fine_ohlcv_loaded。"
        ),
        "patterns": (
            r"selection_artifact_missing_fine_symbols_fallback_to_broad",
            r"no_fine_ohlcv_loaded_fallback_to_broad",
        ),
    },
    {
        "surface_id": "rl_vector_env_subproc_dummy_fallback",
        "title": "RL vector env 请求 subproc 但 fundamental 不兼容时自动改 dummy",
        "category": "model_training",
        "production_layer": "rl_training_vector_env",
        "formal_behavior_impact": "training_execution_mode",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "vector env 请求 subproc 但当前 fundamental/phase-a 不兼容时应显式 blocked/disabled，不得自动改成 dummy 继续宣称 vector env 生效。",
        "retirement_condition": "源码扫描无 fallback_subproc_to_dummy_phase_a；不兼容时 compatibility_status=blocked_subproc_fundamental_incompatible_phase_a。",
        "patterns": (
            r"fallback_subproc_to_dummy_phase_a",
        ),
    },
    {
        "surface_id": "rl_runtime_risk_params_previous_env_fallback",
        "title": "RL env 读取风险参数失败时复用当前 env.risk_params",
        "category": "model_training",
        "production_layer": "rl_training_symbol_env_runtime_risk",
        "formal_behavior_impact": "risk_thresholds_and_reward_features",
        "business_harm": "medium",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "风险参数必须来自 RiskManager 当前 trader 参数或显式 risk_params_override；RiskManager 读取失败时不得复用 env 旧参数，缺阈值应显式 error。",
        "retirement_condition": "源码扫描无 _resolve_runtime_risk_params(fallback=...)；读取失败时返回空参数并由 missing_required_risk_thresholds 暴露。",
        "patterns": (
            r"_resolve_runtime_risk_params\(fallback=",
        ),
    },
    {
        "surface_id": "rl_market_observation_zero_vector_fallback",
        "title": "RL market observation 构建失败时用零向量继续训练",
        "category": "model_training",
        "production_layer": "rl_training_observation_builder",
        "formal_behavior_impact": "training_observation_input",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "per-symbol market observation 构建失败必须显式失败；不得用全零 market_state 继续拼接 observation。",
        "retirement_condition": "源码扫描无 fallback_len + market_state=np.zeros 分支；构建失败抛出 rl_market_observation_build_failed。",
        "patterns": (
            r"fallback_len",
            r"market_state\s*=\s*np\.zeros",
        ),
    },
    {
        "surface_id": "rl_self_bootstrap_load_failed_scratch_fallback",
        "title": "RL self-bootstrap 父模型加载失败时改 scratch 继续训练",
        "category": "model_training",
        "production_layer": "rl_training_warm_start",
        "formal_behavior_impact": "training_parent_model_and_budget",
        "business_harm": "high",
        "retirement_priority": "P1_retired_source_removed",
        "current_policy": "retired_source_removed",
        "recommendation": "明确 self_bootstrap_continue 时父模型必须可加载；加载失败应显式失败，不得改 scratch 并切换 cold-start budget。",
        "retirement_condition": "源码扫描无 self_bootstrap_fallback_reason / incumbent_load_failed scratch fallback；加载失败抛出 self_bootstrap_incumbent_load_failed。",
        "patterns": (
            r"self_bootstrap_fallback_reason",
            r"self_bootstrap\\[\"fallback_reason\"\\]",
        ),
    },
)


def _resolve_repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _safe_read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _is_excluded(path: Path) -> bool:
    return any(part in _EXCLUDE_DIR_NAMES for part in path.parts)


def _iter_python_files(*, repo_root: Path, scan_roots: tuple[str, ...]) -> list[Path]:
    files: list[Path] = []
    for root_name in scan_roots:
        root = repo_root / root_name
        if not root.exists():
            continue
        if root.is_file() and root.suffix == ".py":
            files.append(root)
            continue
        for path in root.rglob("*.py"):
            rel = path.relative_to(repo_root)
            if _is_excluded(rel):
                continue
            if rel.as_posix() == "zservices/preflight/formal_fallback_inventory_service.py":
                continue
            files.append(path)
    return sorted({str(path): path for path in files}.values(), key=lambda p: p.as_posix())


def _scan_source_refs(
    *,
    repo_root: Path,
    scan_roots: tuple[str, ...],
    max_refs_per_surface: int,
) -> dict[str, list[dict[str, Any]]]:
    compiled = {
        str(surface["surface_id"]): [re.compile(str(pattern)) for pattern in surface.get("patterns", ())]
        for surface in _SURFACES
    }
    refs: dict[str, list[dict[str, Any]]] = {str(surface["surface_id"]): [] for surface in _SURFACES}
    for path in _iter_python_files(repo_root=repo_root, scan_roots=scan_roots):
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        rel = path.relative_to(repo_root).as_posix()
        for lineno, line in enumerate(lines, start=1):
            for surface_id, regexes in compiled.items():
                if len(refs[surface_id]) >= int(max_refs_per_surface):
                    continue
                if not any(regex.search(line) for regex in regexes):
                    continue
                refs[surface_id].append(
                    {
                        "path": rel,
                        "line": int(lineno),
                        "snippet": line.strip()[:220],
                    }
                )
    return refs


def _latest_plan_dir(repo_root: Path) -> Path | None:
    plans_root = repo_root / "reports" / "trader_plans"
    if not plans_root.exists():
        return None
    dirs = sorted([path for path in plans_root.iterdir() if path.is_dir()], key=lambda p: p.name)
    return dirs[-1] if dirs else None


def _append(evidence: dict[str, list[dict[str, Any]]], surface_id: str, row: dict[str, Any]) -> None:
    evidence.setdefault(surface_id, []).append(row)


def _count_nested_string(value: object, needle: str) -> int:
    if isinstance(value, dict):
        return sum(_count_nested_string(v, needle) for v in value.values())
    if isinstance(value, list):
        return sum(_count_nested_string(v, needle) for v in value)
    return 1 if str(value) == needle else 0


def _scan_plan_runtime(*, repo_root: Path, evidence: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    latest_dir = _latest_plan_dir(repo_root)
    summary: dict[str, Any] = {
        "latest_plan_dir": latest_dir.relative_to(repo_root).as_posix() if latest_dir else None,
        "plan_files_scanned": 0,
    }
    if latest_dir is None:
        return summary
    for path in sorted(latest_dir.glob("trading_plan*.json")):
        payload = _safe_read_json(path)
        if not isinstance(payload, dict):
            continue
        summary["plan_files_scanned"] = int(summary["plan_files_scanned"]) + 1
        rel = path.relative_to(repo_root).as_posix()
        diagnostics = payload.get("diagnostics") if isinstance(payload.get("diagnostics"), dict) else {}
        executable = (
            diagnostics.get("executable_orders")
            if isinstance(diagnostics.get("executable_orders"), dict)
            else {}
        )
        fallback_count = int(executable.get("seat_budget_signal_fallback_count") or 0)
        if fallback_count > 0:
            _append(
                evidence,
                "order_signal_meta_budget_fallback",
                {
                    "path": rel,
                    "count": fallback_count,
                    "preview": executable.get("seat_budget_signal_fallback_preview") or [],
                },
            )
        constraint_count = _count_nested_string(
            payload,
            "seat_ledger_named_seat_missing_budget_limit_fallback",
        )
        if constraint_count > 0:
            _append(
                evidence,
                "seat_ledger_named_seat_budget_limit_fallback",
                {
                    "path": rel,
                    "count": int(constraint_count),
                },
            )
        rebalance = (
            executable.get("rebalance_scheduler")
            if isinstance(executable.get("rebalance_scheduler"), dict)
            else {}
        )
        if rebalance.get("candidate_mode_safe_fallback") or "fallback" in str(rebalance.get("reason") or ""):
            _append(
                evidence,
                "rebalance_scheduler_candidate_safe_fallback",
                {
                    "path": rel,
                    "status": rebalance.get("status"),
                    "reason": rebalance.get("reason"),
                    "candidate_mode_safe_fallback": rebalance.get("candidate_mode_safe_fallback"),
                },
            )
        position_sizing = (
            diagnostics.get("position_sizing_preview")
            if isinstance(diagnostics.get("position_sizing_preview"), dict)
            else {}
        )
        formal_boundary = (
            position_sizing.get("formal_boundary")
            if isinstance(position_sizing.get("formal_boundary"), dict)
            else {}
        )
        if formal_boundary.get("candidate_mode_safe_fallback"):
            _append(
                evidence,
                "position_sizing_candidate_safe_fallback",
                {
                    "path": rel,
                    "status": position_sizing.get("status"),
                    "reason": position_sizing.get("reason"),
                    "candidate_mode_safe_fallback": formal_boundary.get("candidate_mode_safe_fallback"),
                },
            )
        if '"fallback_blocked": true' in json.dumps(payload, ensure_ascii=False).lower():
            _append(evidence, "rl_serving_rule_fallback_blocked", {"path": rel, "status": "blocked"})
    return summary


def _scan_runtime_files(*, repo_root: Path, evidence: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    runtime_summary: dict[str, Any] = {}
    stock_selection = _safe_read_json(repo_root / "runtime_data" / "stock_selection_by_trader.json")
    if isinstance(stock_selection, dict):
        by_trader = (
            stock_selection.get("stock_selection_by_trader")
            if isinstance(stock_selection.get("stock_selection_by_trader"), dict)
            else {}
        )
        for trader, row in by_trader.items():
            diagnostics = row.get("diagnostics") if isinstance(row, dict) and isinstance(row.get("diagnostics"), dict) else {}
            stock_basic = (
                diagnostics.get("stock_basic_snapshot")
                if isinstance(diagnostics.get("stock_basic_snapshot"), dict)
                else {}
            )
            if bool(stock_basic.get("fallback_used")):
                _append(
                    evidence,
                    "stock_basic_future_snapshot_fallback",
                    {
                        "path": "runtime_data/stock_selection_by_trader.json",
                        "trader": str(trader),
                        "snapshot": dict(stock_basic),
                    },
                )
            missing_count = int(diagnostics.get("style_fit_formal_blend_missing_count") or 0)
            if missing_count > 0:
                _append(
                    evidence,
                    "style_fit_missing_degraded_ranker_result_retained",
                    {
                        "path": "runtime_data/stock_selection_by_trader.json",
                        "trader": str(trader),
                        "missing_count": missing_count,
                        "policy": diagnostics.get("style_fit_missing_policy"),
                    },
                )

    paper = _safe_read_json(repo_root / "runtime_data" / "paper_trading_last.json")
    if isinstance(paper, dict):
        paper_text = json.dumps(paper, ensure_ascii=False)
        if "paper_window_too_short_after_epoch_reset" in paper_text or "_seed_paper" in str(paper.get("run_id") or ""):
            _append(
                evidence,
                "account_epoch_cold_start_seed",
                {
                    "path": "runtime_data/paper_trading_last.json",
                    "status": paper.get("status"),
                    "run_id": paper.get("run_id"),
                    "window_end": paper.get("window_end"),
                },
            )

    registry = _safe_read_json(repo_root / "runtime_data" / "trader_rl_incumbent_registry.json")
    if isinstance(registry, dict):
        registry_text = json.dumps(registry, ensure_ascii=False)
        degraded_count = registry_text.count("degraded_read")
        if degraded_count > 0:
            _append(
                evidence,
                "rl_promotion_degraded_read_metrics",
                {
                    "path": "runtime_data/trader_rl_incumbent_registry.json",
                    "degraded_read_occurrences": int(degraded_count),
                },
            )
    return runtime_summary


def _surface_status(*, surface: dict[str, Any], evidence_count: int) -> str:
    policy = str(surface.get("current_policy") or "")
    if evidence_count > 0:
        if policy == "keep_fail_closed":
            return "protective_triggered"
        if policy == "not_fallback_reset_seed":
            return "reset_seed_observed"
        return "active_triggered"
    if policy == "keep_fail_closed":
        return "protective_not_triggered"
    if policy == "not_fallback_reset_seed":
        return "reset_seed_not_observed"
    return "not_observed_in_current_runtime"


def _counts_as_active_fallback(row: dict[str, Any]) -> bool:
    if not bool(row.get("current_runtime_triggered")):
        return False
    policy = str(row.get("current_policy") or "")
    return policy not in {"keep_fail_closed", "not_fallback_reset_seed"}


def generate_formal_fallback_inventory(
    *,
    repo_root: str | Path | None = None,
    scan_roots: tuple[str, ...] = DEFAULT_SCAN_ROOTS,
    write: bool = True,
    max_source_refs_per_surface: int = 20,
    max_evidence_samples_per_surface: int = 20,
) -> dict[str, Any]:
    """Generate a facts-only inventory for formal-chain fallback surfaces."""
    root = (Path(repo_root) if repo_root is not None else _resolve_repo_root()).resolve()
    source_refs = _scan_source_refs(
        repo_root=root,
        scan_roots=scan_roots,
        max_refs_per_surface=int(max_source_refs_per_surface),
    )
    runtime_evidence: dict[str, list[dict[str, Any]]] = {str(surface["surface_id"]): [] for surface in _SURFACES}
    plan_summary = _scan_plan_runtime(repo_root=root, evidence=runtime_evidence)
    runtime_summary = _scan_runtime_files(repo_root=root, evidence=runtime_evidence)

    surfaces: list[dict[str, Any]] = []
    for surface in _SURFACES:
        surface_id = str(surface["surface_id"])
        evidence = list(runtime_evidence.get(surface_id) or [])
        source = list(source_refs.get(surface_id) or [])
        row = {k: v for k, v in surface.items() if k != "patterns"}
        row.update(
            {
                "source_ref_count": int(len(source)),
                "source_ref_samples": source[: int(max_source_refs_per_surface)],
                "current_runtime_triggered": bool(evidence),
                "current_runtime_evidence_count": int(len(evidence)),
                "current_runtime_evidence_samples": evidence[: int(max_evidence_samples_per_surface)],
                "status": _surface_status(surface=surface, evidence_count=len(evidence)),
            }
        )
        surfaces.append(row)

    priority_counts = Counter(str(row.get("retirement_priority") or "") for row in surfaces)
    policy_counts = Counter(str(row.get("current_policy") or "") for row in surfaces)
    status_counts = Counter(str(row.get("status") or "") for row in surfaces)
    behavior_counts = Counter(str(row.get("formal_behavior_impact") or "") for row in surfaces)
    active = [row for row in surfaces if _counts_as_active_fallback(row)]
    retire_first = [
        row
        for row in surfaces
        if str(row.get("retirement_priority") or "").startswith(("P0", "P1"))
        and str(row.get("current_policy") or "")
        not in {
            "keep_fail_closed",
            "not_fallback_reset_seed",
            "retired_current_epoch_missing_on_weak_evidence",
            "retired_source_removed",
        }
    ]
    run_id = uuid.uuid4().hex[:12]
    out: dict[str, Any] = {
        "run_id": f"formal_fallback_inventory_{run_id}",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "facts_only": True,
        "status": "ok",
        "inputs": {
            "repo_root": str(root).replace("\\", "/"),
            "scan_roots": list(scan_roots),
            "scanned_plan_summary": plan_summary,
            "runtime_summary": runtime_summary,
        },
        "summary": {
            "surface_count": int(len(surfaces)),
            "active_triggered_surface_count": int(len(active)),
            "active_triggered_surface_ids": [str(row.get("surface_id")) for row in active],
            "priority_counts": dict(priority_counts),
            "policy_counts": dict(policy_counts),
            "status_counts": dict(status_counts),
            "formal_behavior_impact_counts": dict(behavior_counts),
            "retire_first_surface_ids": [str(row.get("surface_id")) for row in retire_first],
        },
        "governance_policy": {
            "default": "正式链 fallback 默认应退役或转 fail-fast；只读诊断和保护性 fail-closed 例外。",
            "do_not_silently_mask": "模型、账户、选股、订单、仓位、正式数据窗口失败不得用旧逻辑/假数据包装成正常结果。",
            "preferred_fix": "优先提高数据、模型、账户和席位预算供给质量，而不是新增门禁或扩大兜底。",
        },
        "surfaces": surfaces,
    }

    if write:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(OUT_HIST_DIR / f"{out['run_id']}.json", out)
        out["artifacts"] = {
            "last": str(OUT_LAST).replace("\\", "/"),
            "history_dir": str(OUT_HIST_DIR).replace("\\", "/"),
        }
    return out


__all__ = [
    "DEFAULT_SCAN_ROOTS",
    "OUT_HIST_DIR",
    "OUT_LAST",
    "generate_formal_fallback_inventory",
]
