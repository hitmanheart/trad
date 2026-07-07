"""
文件路径：zservices/preflight/context_hub_manifest_service.py
文件名：context_hub_manifest_service.py
文件职责：
- 只读复用正式 `runtime_data/*` 与 `reports/*` 的关键资产，生成统一资料总目录；
- 把 review / evaluation / training / paper / governance / accounting / market 收口成一个主索引和多个主题索引；
- 只写索引与指针，不复制正文，不新增第二套正式事实。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import NotRequired, TypedDict

from zservices.preflight.held_action_score_report_service import (
    OUT_HISTORY_DIR_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_HISTORY_DIR_RELATIVE_PATH,
    OUT_LAST_RELATIVE_PATH as HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
)
from zservices.preflight.style_fit_shadow_report_service import (
    OUT_HISTORY_DIR_RELATIVE_PATH as STYLE_FIT_OUT_HISTORY_DIR_RELATIVE_PATH,
    OUT_LAST_RELATIVE_PATH as STYLE_FIT_OUT_LAST_RELATIVE_PATH,
)

SCHEMA_VERSION = "context_hub_manifest_v1"
TOPIC_SCHEMA_VERSION = "context_hub_topic_index_v1"
DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_OUTPUT_ROOT = Path("runtime_data") / "context_hub"


class ContextHubAssetSpec(TypedDict):
    key: str
    topic: str
    snapshot_path: Path
    required: bool
    priority: int
    summary: str
    tags: list[str]
    upstream_ssot: list[str]
    history_dir: NotRequired[Path]
    rootcause_layers: NotRequired[list[str]]


class ContextHubAssetRow(TypedDict):
    key: str
    topic: str
    priority: int
    required: bool
    exists: bool
    snapshot_path: str
    history_dir: str
    summary: str
    as_of_date: str
    window_end: str
    updated_at: str
    payload_kind: str
    file_size_bytes: int
    tags: list[str]
    upstream_ssot: list[str]
    rootcause_layers: list[str]


class ContextHubTopicPayload(TypedDict):
    schema_version: str
    generated_at: str
    topic: str
    summary: str
    read_only: bool
    input_root: str
    output_root: str
    as_of_date: str
    index_path: str
    asset_count: int
    available_asset_count: int
    latest_asset_updated_at: str
    assets: list[ContextHubAssetRow]
    _history_dir: str
    note: str


class ContextHubTopicIndexRow(TypedDict):
    topic: str
    summary: str
    index_path: str
    asset_count: int
    available_asset_count: int
    latest_asset_updated_at: str


class ContextHubReferenceRoot(TypedDict):
    key: str
    path: str
    summary: str
    exists: bool


class ContextHubReferenceRootSpec(TypedDict):
    key: str
    path: str
    summary: str


class ContextHubRecommendedCommand(TypedDict):
    name: str
    purpose: str
    command: str


class ContextHubManifestPayload(TypedDict):
    schema_version: str
    generated_at: str
    status: str
    read_only: bool
    input_root: str
    output_root: str
    as_of_date: str
    missing_required_assets: list[str]
    topic_order: list[str]
    topic_indexes: list[ContextHubTopicIndexRow]
    input_sources: dict[str, str | None]
    assets: list[ContextHubAssetRow]
    reference_roots: list[ContextHubReferenceRoot]
    recommended_commands: list[ContextHubRecommendedCommand]
    redlines: list[str]
    note: str


_ASSET_SPECS: tuple[ContextHubAssetSpec, ...] = (
    {
        "key": "review_case_pack",
        "topic": "review",
        "snapshot_path": Path("review") / "review_case_pack_last.json",
        "history_dir": Path("review") / "review_case_pack_history",
        "required": True,
        "priority": 10,
        "summary": "统一复盘案卷正式快照。",
        "tags": ["review", "memory_chain", "formal"],
        "upstream_ssot": ["review_case_pack"],
        "rootcause_layers": ["cognitive_review", "formal_evaluation"],
    },
    {
        "key": "review_memory",
        "topic": "review",
        "snapshot_path": Path("review") / "review_memory_last.json",
        "history_dir": Path("review") / "review_memory_history",
        "required": True,
        "priority": 20,
        "summary": "长期记忆摘要正式快照。",
        "tags": ["review", "memory_chain", "formal"],
        "upstream_ssot": ["review_case_pack"],
        "rootcause_layers": ["cognitive_review"],
    },
    {
        "key": "strategy_quality",
        "topic": "review",
        "snapshot_path": Path("review") / "strategy_quality_last.json",
        "history_dir": Path("review") / "strategy_quality_history",
        "required": True,
        "priority": 30,
        "summary": "最近窗口质量趋势正式快照。",
        "tags": ["review", "quality", "formal"],
        "upstream_ssot": ["review_case_pack"],
        "rootcause_layers": ["cognitive_review"],
    },
    {
        "key": "cloud_review",
        "topic": "review",
        "snapshot_path": Path("review") / "cloud_review_last.json",
        "history_dir": Path("review") / "cloud_review_history",
        "required": False,
        "priority": 40,
        "summary": "云端只读归因快照（可选）。",
        "tags": ["review", "cloud", "optional"],
        "upstream_ssot": ["review_case_pack", "review_memory", "strategy_quality"],
        "rootcause_layers": ["cognitive_review", "formal_evaluation"],
    },
    {
        "key": "trading_plan_offline_eval",
        "topic": "evaluation",
        "snapshot_path": Path("trading_plan_offline_eval_last.json"),
        "history_dir": Path("trading_plan_offline_eval_history"),
        "required": True,
        "priority": 10,
        "summary": "正式离线评估快照。",
        "tags": ["evaluation", "formal", "money"],
        "upstream_ssot": ["trading_plan_offline_eval"],
        "rootcause_layers": ["formal_evaluation"],
    },
    {
        "key": "promotion_evidence",
        "topic": "evaluation",
        "snapshot_path": Path("promotion_evidence_last.json"),
        "history_dir": Path("promotion_evidence_history"),
        "required": True,
        "priority": 20,
        "summary": "正式晋级证据快照。",
        "tags": ["evaluation", "promotion", "formal"],
        "upstream_ssot": ["promotion_evidence"],
        "rootcause_layers": ["formal_evaluation", "execution_constraints"],
    },
    {
        "key": "trade_gate_offline_compare",
        "topic": "evaluation",
        "snapshot_path": Path("trade_gate_offline_compare_last.json"),
        "history_dir": Path("trade_gate_offline_compare_history"),
        "required": False,
        "priority": 30,
        "summary": "TradeGate 对照快照。",
        "tags": ["evaluation", "gate", "optional"],
        "upstream_ssot": ["trade_gate_offline_compare"],
        "rootcause_layers": ["execution_constraints", "formal_evaluation"],
    },
    {
        "key": "weekly_governance_review",
        "topic": "governance",
        "snapshot_path": Path("weekly_governance_review_last.json"),
        "history_dir": Path("weekly_governance_review_history"),
        "required": False,
        "priority": 10,
        "summary": "周度治理聚合快照。",
        "tags": ["governance", "weekly", "formal"],
        "upstream_ssot": ["weekly_governance_review"],
        "rootcause_layers": ["team_gate", "posterior_sizing", "cognitive_review"],
    },
    {
        "key": "weekly_evidence_progress",
        "topic": "governance",
        "snapshot_path": Path("weekly_evidence_progress_last.json"),
        "history_dir": Path("weekly_evidence_progress_history"),
        "required": False,
        "priority": 15,
        "summary": "周度证据推进快照。",
        "tags": ["governance", "progress", "formal"],
        "upstream_ssot": ["weekly_evidence_progress"],
        "rootcause_layers": ["formal_evaluation"],
    },
    {
        "key": "walk_forward_governance_report",
        "topic": "governance",
        "snapshot_path": Path("governance") / "walk_forward_governance_report_last.json",
        "history_dir": Path("governance") / "walk_forward_governance_report_history",
        "required": False,
        "priority": 20,
        "summary": "跨窗口治理摘要快照。",
        "tags": ["governance", "walk_forward", "optional"],
        "upstream_ssot": ["walk_forward_governance_report"],
    },
    {
        "key": "trading_policy_tuning",
        "topic": "policy",
        "snapshot_path": Path("trading_policy_tuning_last.json"),
        "history_dir": Path("trading_policy_tuning_history"),
        "required": False,
        "priority": 10,
        "summary": "交易策略调参快照。",
        "tags": ["policy", "tuning", "formal"],
        "upstream_ssot": ["trading_policy_tuning"],
    },
    {
        "key": "trading_policy_tuning_gate_preview",
        "topic": "policy",
        "snapshot_path": Path("trading_policy_tuning_gate_preview_last.json"),
        "history_dir": Path("trading_policy_tuning_gate_preview_history"),
        "required": False,
        "priority": 20,
        "summary": "交易策略调参门禁预览快照。",
        "tags": ["policy", "gate_preview", "formal"],
        "upstream_ssot": ["trading_policy_tuning_gate_preview"],
    },
    {
        "key": "trading_policy_chain",
        "topic": "policy",
        "snapshot_path": Path("trading_policy_chain_last.json"),
        "history_dir": Path("trading_policy_chain_history"),
        "required": False,
        "priority": 30,
        "summary": "交易策略链路证据快照。",
        "tags": ["policy", "chain", "formal"],
        "upstream_ssot": ["trading_policy_chain"],
    },
    {
        "key": "market_env_trader_weight_policy",
        "topic": "policy",
        "snapshot_path": Path("market_env_trader_weight_policy_last.json"),
        "history_dir": Path("market_env_trader_weight_policy_history"),
        "required": False,
        "priority": 40,
        "summary": "MarketEnv 权重策略快照。",
        "tags": ["policy", "market_env", "formal"],
        "upstream_ssot": ["market_env_trader_weight_policy"],
        "rootcause_layers": ["team_gate"],
    },
    {
        "key": "position_sizing_mode_policy",
        "topic": "policy",
        "snapshot_path": Path("position_sizing_mode_policy_last.json"),
        "history_dir": Path("position_sizing_mode_policy_history"),
        "required": False,
        "priority": 50,
        "summary": "仓位模式策略快照。",
        "tags": ["policy", "position_sizing", "formal"],
        "upstream_ssot": ["position_sizing_mode_policy"],
        "rootcause_layers": ["posterior_sizing"],
    },
    {
        "key": "position_sizing_rootcause",
        "topic": "policy",
        "snapshot_path": Path("position_sizing_rootcause_last.json"),
        "history_dir": Path("position_sizing_rootcause_history"),
        "required": False,
        "priority": 60,
        "summary": "仓位问题根因快照。",
        "tags": ["policy", "rootcause", "formal"],
        "upstream_ssot": ["position_sizing_rootcause"],
        "rootcause_layers": ["posterior_sizing", "formal_evaluation"],
    },
    {
        "key": "training_history",
        "topic": "training",
        "snapshot_path": Path("training_history.json"),
        "history_dir": Path("training_runs"),
        "required": False,
        "priority": 10,
        "summary": "训练历史总账快照。",
        "tags": ["training", "history"],
        "upstream_ssot": ["training_history"],
        "rootcause_layers": ["training_behavior"],
    },
    {
        "key": "trader_rl_incumbent_registry",
        "topic": "training",
        "snapshot_path": Path("trader_rl_incumbent_registry.json"),
        "history_dir": Path("training_runs"),
        "required": False,
        "priority": 20,
        "summary": "当前冠军登记快照。",
        "tags": ["training", "registry", "formal"],
        "upstream_ssot": ["trader_rl_incumbent_registry"],
        "rootcause_layers": ["training_behavior", "formal_evaluation"],
    },
    {
        "key": "stock_selection_quality",
        "topic": "training",
        "snapshot_path": Path("stock_selection_quality_last.json"),
        "history_dir": Path("stock_selection_quality_history"),
        "required": False,
        "priority": 25,
        "summary": "ICIR 选股质量快照；用于判断上游候选排序是否仍有信息含量。",
        "tags": ["training", "selector_quality", "research"],
        "upstream_ssot": ["stock_selection_quality"],
        "rootcause_layers": ["upstream_selection"],
    },
    {
        "key": "rl_attribution",
        "topic": "training",
        "snapshot_path": Path("rl_attribution_last.json"),
        "history_dir": Path("rl_attribution_history"),
        "required": False,
        "priority": 26,
        "summary": "RL 归因摘要；先看当前更像上游选股、执行、治理还是市场环境在拖累赚钱结果。",
        "tags": ["training", "rl", "attribution", "research"],
        "upstream_ssot": ["rl_attribution", "trading_plan_offline_eval", "promotion_evidence", "stock_selection_quality"],
        "rootcause_layers": ["upstream_selection", "training_behavior", "team_gate", "execution_constraints"],
    },
    {
        "key": "profit_path_diagnostics",
        "topic": "training",
        "snapshot_path": Path("profit_path_diagnostics_last.json"),
        "history_dir": Path("profit_path_diagnostics_history"),
        "required": False,
        "priority": 26,
        "summary": "赚钱链条诊断；帮助判断 team 是否真增益、哪一层在吃利润、seat 是否挤占 trader 机会。",
        "tags": ["training", "money", "diagnostics", "research"],
        "upstream_ssot": ["profit_path_diagnostics", "trading_plan_offline_eval", "promotion_evidence"],
        "rootcause_layers": ["formal_evaluation", "upstream_selection", "posterior_sizing", "team_gate", "execution_constraints"],
    },
    {
        "key": "stock_selection_quality_weekly_rollup",
        "topic": "training",
        "snapshot_path": Path("stock_selection_quality_weekly_rollup_last.json"),
        "history_dir": Path("stock_selection_quality_weekly_rollup_history"),
        "required": False,
        "priority": 27,
        "summary": "ICIR 周度汇总；帮助对比真实周度与回放周度的稳定性。",
        "tags": ["training", "selector_quality", "weekly_rollup", "research"],
        "upstream_ssot": ["stock_selection_quality_weekly_rollup"],
        "rootcause_layers": ["upstream_selection"],
    },
    {
        "key": "stock_selection_quality_regime_slice",
        "topic": "training",
        "snapshot_path": Path("stock_selection_quality_regime_slice_last.json"),
        "history_dir": Path("stock_selection_quality_regime_slice_history"),
        "required": False,
        "priority": 28,
        "summary": "ICIR 市场环境切片；帮助看不同盘面下排序质量是否稳定。",
        "tags": ["training", "selector_quality", "regime_slice", "research"],
        "upstream_ssot": ["stock_selection_quality_regime_slice"],
        "rootcause_layers": ["upstream_selection", "team_gate"],
    },
    {
        "key": "stock_selection_factor_governance",
        "topic": "training",
        "snapshot_path": Path("stock_selection_factor_governance_last.json"),
        "history_dir": Path("stock_selection_factor_governance_history"),
        "required": False,
        "priority": 29,
        "summary": "ICIR 特征组治理只读层；帮助判断哪些特征组更值得继续观察。",
        "tags": ["training", "selector_quality", "factor_governance", "research"],
        "upstream_ssot": ["stock_selection_factor_governance"],
        "rootcause_layers": ["upstream_selection"],
    },
    {
        "key": "rl_training_homogeneity",
        "topic": "training",
        "snapshot_path": Path("tmp") / "rl_training_homogeneity_last.json",
        "history_dir": Path("tmp") / "rl_training_homogeneity_history",
        "required": False,
        "priority": 30,
        "summary": "训练同质化研究快照。",
        "tags": ["training", "homogeneity", "research"],
        "upstream_ssot": ["rl_training_homogeneity"],
        "rootcause_layers": ["training_behavior"],
    },
    {
        "key": "rl_learning_fields_shadow_report",
        "topic": "training",
        "snapshot_path": Path("tmp") / "rl_learning_fields_shadow_report_last.json",
        "history_dir": Path("tmp") / "rl_learning_fields_shadow_report_history",
        "required": False,
        "priority": 40,
        "summary": "学习字段影子报告快照。",
        "tags": ["training", "shadow", "research"],
        "upstream_ssot": ["rl_learning_fields_shadow_report"],
        "rootcause_layers": ["training_behavior"],
    },
    {
        "key": "score_return_calibration",
        "topic": "training",
        "snapshot_path": Path("score_return_calibration_last.json"),
        "history_dir": Path("score_return_calibration_history"),
        "required": False,
        "priority": 50,
        "summary": "分数到收益校准快照。",
        "tags": ["training", "calibration", "research"],
        "upstream_ssot": ["score_return_calibration"],
        "rootcause_layers": ["posterior_sizing"],
    },
    {
        "key": "position_sizing_posterior",
        "topic": "training",
        "snapshot_path": Path("position_sizing_posterior_last.json"),
        "history_dir": Path("position_sizing_posterior_history"),
        "required": False,
        "priority": 60,
        "summary": "仓位后验快照。",
        "tags": ["training", "position_sizing", "research"],
        "upstream_ssot": ["position_sizing_posterior"],
        "rootcause_layers": ["posterior_sizing"],
    },
    {
        "key": "paper_trading",
        "topic": "paper",
        "snapshot_path": Path("paper_trading_last.json"),
        "history_dir": Path("paper_trading_history"),
        "required": False,
        "priority": 10,
        "summary": "纸面交易事实快照。",
        "tags": ["paper", "execution", "research"],
        "upstream_ssot": ["paper_trading"],
        "rootcause_layers": ["formal_evaluation", "execution_constraints"],
    },
    {
        "key": "paper_trading_feedback",
        "topic": "paper",
        "snapshot_path": Path("paper_trading_feedback_last.json"),
        "history_dir": Path("paper_trading_feedback_history"),
        "required": False,
        "priority": 20,
        "summary": "纸面交易反馈快照。",
        "tags": ["paper", "feedback", "research"],
        "upstream_ssot": ["paper_trading_feedback"],
        "rootcause_layers": ["execution_constraints"],
    },
    {
        "key": "stock_selector_registry",
        "topic": "selector",
        "snapshot_path": Path("stock_selector_registry__global.json"),
        "required": False,
        "priority": 10,
        "summary": "正式选股注册表快照。",
        "tags": ["selector", "registry", "formal"],
        "upstream_ssot": ["stock_selector_registry"],
        "rootcause_layers": ["upstream_selection"],
    },
    {
        "key": "style_fit_shadow_report",
        "topic": "selector",
        "snapshot_path": STYLE_FIT_OUT_LAST_RELATIVE_PATH,
        "history_dir": STYLE_FIT_OUT_HISTORY_DIR_RELATIVE_PATH,
        "required": False,
        "priority": 15,
        "summary": "候选风格适配影子读板快照。",
        "tags": ["selector", "style_fit", "shadow", "research"],
        "upstream_ssot": ["style_fit_shadow_report", "stock_selection_history", "stock_selector_registry"],
        "rootcause_layers": ["upstream_selection"],
    },
    {
        "key": "held_action_score_report",
        "topic": "selector",
        "snapshot_path": HELD_ACTION_SCORE_OUT_LAST_RELATIVE_PATH,
        "history_dir": HELD_ACTION_SCORE_OUT_HISTORY_DIR_RELATIVE_PATH,
        "required": False,
        "priority": 16,
        "summary": "已持仓动作影子读板快照。",
        "tags": ["selector", "held_action", "shadow", "research"],
        "upstream_ssot": ["held_action_score_report", "trader_plans", "held_reasoning_snapshot"],
        "rootcause_layers": ["upstream_selection", "execution_constraints"],
    },
    {
        "key": "structure_intent_report",
        "topic": "selector",
        "snapshot_path": Path("tmp") / "structure_intent_fullscope" / "structure_intent_manifest_last.json",
        "history_dir": Path("tmp") / "structure_intent_fullscope" / "structure_intent_report_history",
        "required": False,
        "priority": 17,
        "summary": "结构意图 research-only 读板快照。",
        "tags": ["selector", "structure_intent", "research", "shadow"],
        "upstream_ssot": ["structure_intent_report", "stock_selection_history", "stock_behavior"],
        "rootcause_layers": ["upstream_selection"],
    },
    {
        "key": "stock_selector_auto_promotion",
        "topic": "selector",
        "snapshot_path": Path("stock_selector_auto_promotion_last.json"),
        "history_dir": Path("stock_selector_auto_promotion_history"),
        "required": False,
        "priority": 20,
        "summary": "选股自动晋升回执快照。",
        "tags": ["selector", "promotion", "formal"],
        "upstream_ssot": ["stock_selector_auto_promotion"],
        "rootcause_layers": ["upstream_selection", "formal_evaluation"],
    },
    {
        "key": "candidate_generation_registry",
        "topic": "selector",
        "snapshot_path": Path("candidate_generation_registry__global.json"),
        "history_dir": Path("candidate_history"),
        "required": False,
        "priority": 30,
        "summary": "候选生成注册表快照。",
        "tags": ["selector", "candidate", "formal"],
        "upstream_ssot": ["candidate_generation_registry"],
        "rootcause_layers": ["upstream_selection"],
    },
    {
        "key": "stock_behavior",
        "topic": "selector",
        "snapshot_path": Path("stock_behavior_last.json"),
        "history_dir": Path("stock_behavior_history"),
        "required": False,
        "priority": 40,
        "summary": "股票行为特征快照。",
        "tags": ["selector", "behavior", "formal"],
        "upstream_ssot": ["stock_behavior"],
        "rootcause_layers": ["upstream_selection"],
    },
    {
        "key": "account_snapshot",
        "topic": "accounting",
        "snapshot_path": Path("accounting") / "account_snapshot_last.json",
        "history_dir": Path("accounting") / "account_snapshot_history",
        "required": False,
        "priority": 10,
        "summary": "账户快照。",
        "tags": ["accounting", "account", "formal"],
        "upstream_ssot": ["account_snapshot"],
    },
    {
        "key": "seat_ledger",
        "topic": "accounting",
        "snapshot_path": Path("accounting") / "seat_ledger_last.json",
        "history_dir": Path("accounting") / "seat_ledger_history",
        "required": False,
        "priority": 20,
        "summary": "席位账本快照。",
        "tags": ["accounting", "seat", "formal"],
        "upstream_ssot": ["seat_ledger"],
        "rootcause_layers": ["execution_constraints"],
    },
    {
        "key": "team_account_exposure",
        "topic": "accounting",
        "snapshot_path": Path("team_account_exposure_last.json"),
        "history_dir": Path("team_account_exposure_history"),
        "required": False,
        "priority": 30,
        "summary": "团队总账户暴露快照。",
        "tags": ["accounting", "exposure", "formal"],
        "upstream_ssot": ["team_account_exposure"],
        "rootcause_layers": ["execution_constraints"],
    },
    {
        "key": "team_seat_budget",
        "topic": "accounting",
        "snapshot_path": Path("team_seat_budget_last.json"),
        "history_dir": Path("team_seat_budget_history"),
        "required": False,
        "priority": 40,
        "summary": "团队席位预算快照。",
        "tags": ["accounting", "budget", "formal"],
        "upstream_ssot": ["team_seat_budget"],
        "rootcause_layers": ["team_gate", "execution_constraints"],
    },
    {
        "key": "market_env_regime_similarity",
        "topic": "market",
        "snapshot_path": Path("market_env_regime_similarity_last.json"),
        "history_dir": Path("market_env_regime_similarity_history"),
        "required": False,
        "priority": 10,
        "summary": "相似环境快照。",
        "tags": ["market", "regime", "context"],
        "upstream_ssot": ["market_env_regime_similarity"],
        "rootcause_layers": ["team_gate", "cognitive_review"],
    },
    {
        "key": "trading_plan_brief",
        "topic": "market",
        "snapshot_path": Path("trading_plan_brief_last.json"),
        "history_dir": Path("trading_plan_brief_history"),
        "required": False,
        "priority": 20,
        "summary": "结构化简报快照。",
        "tags": ["market", "brief", "context"],
        "upstream_ssot": ["trading_plan_brief"],
        "rootcause_layers": ["cognitive_review", "execution_constraints"],
    },
    {
        "key": "market_env_daily_facts",
        "topic": "market",
        "snapshot_path": Path("market_env_daily_facts_last.json"),
        "history_dir": Path("market_env_daily_facts"),
        "required": False,
        "priority": 30,
        "summary": "市场日级事实指针快照。",
        "tags": ["market", "facts", "context"],
        "upstream_ssot": ["market_env_daily_facts"],
    },
    {
        "key": "d1d2_evidence_chain",
        "topic": "data_quality",
        "snapshot_path": Path("d1d2_evidence_chain_last.json"),
        "history_dir": Path("d1d2_evidence_chain_history"),
        "required": False,
        "priority": 10,
        "summary": "D1/D2 证据链护栏快照。",
        "tags": ["data_quality", "d1d2", "formal"],
        "upstream_ssot": ["d1d2_evidence_chain"],
    },
    {
        "key": "local_market_data_preflight",
        "topic": "data_quality",
        "snapshot_path": Path("local_market_data_preflight_last.json"),
        "history_dir": Path("local_market_data_preflight_history"),
        "required": False,
        "priority": 20,
        "summary": "本地行情预检快照。",
        "tags": ["data_quality", "preflight", "formal"],
        "upstream_ssot": ["local_market_data_preflight"],
    },
    {
        "key": "raw_snapshot_coverage",
        "topic": "data_quality",
        "snapshot_path": Path("raw_snapshot_coverage_last.json"),
        "history_dir": Path("coverage"),
        "required": False,
        "priority": 30,
        "summary": "原始快照覆盖审计快照。",
        "tags": ["data_quality", "coverage", "formal"],
        "upstream_ssot": ["raw_snapshot_coverage"],
    },
    {
        "key": "trade_executability_snapshot_gate",
        "topic": "data_quality",
        "snapshot_path": Path("trade_executability_snapshot_gate_last.json"),
        "history_dir": Path("trade_gate_pre_execution_history"),
        "required": False,
        "priority": 40,
        "summary": "交易可执行性快照门禁。",
        "tags": ["data_quality", "gate", "formal"],
        "upstream_ssot": ["trade_executability_snapshot_gate"],
        "rootcause_layers": ["execution_constraints"],
    },
    {
        "key": "d1_observation_preflight",
        "topic": "data_quality",
        "snapshot_path": Path("d1_observation_preflight_last.json"),
        "history_dir": Path("d1_observation_preflight_history"),
        "required": False,
        "priority": 50,
        "summary": "D1 观察预检快照。",
        "tags": ["data_quality", "observation", "formal"],
        "upstream_ssot": ["d1_observation_preflight"],
    },
    {
        "key": "unified_metadata_recent_consistency",
        "topic": "data_quality",
        "snapshot_path": Path("unified_metadata_recent_consistency_last.json"),
        "history_dir": Path("unified_metadata_recent_consistency_history"),
        "required": False,
        "priority": 60,
        "summary": "统一元数据近期一致性快照。",
        "tags": ["data_quality", "metadata", "formal"],
        "upstream_ssot": ["unified_metadata_recent_consistency"],
    },
    {
        "key": "local_data_coverage",
        "topic": "data_quality",
        "snapshot_path": Path("local_data_coverage_last.json"),
        "history_dir": Path("local_data_coverage_history"),
        "required": False,
        "priority": 70,
        "summary": "本地数据覆盖率快照。",
        "tags": ["data_quality", "coverage", "formal"],
        "upstream_ssot": ["local_data_coverage"],
    },
)

_TOPIC_ORDER = (
    "evaluation",
    "governance",
    "policy",
    "review",
    "training",
    "paper",
    "selector",
    "accounting",
    "market",
    "data_quality",
)

_TOPIC_SUMMARIES: dict[str, str] = {
    "evaluation": "正式评估与晋级证据目录。",
    "governance": "治理与跨窗口证据目录。",
    "policy": "策略调参与权重策略目录。",
    "review": "复盘案卷与长期记忆目录。",
    "training": "训练历史与研究快照目录。",
    "paper": "纸面交易事实与反馈目录。",
    "selector": "选股注册表与自动晋升目录。",
    "accounting": "账户、席位与预算目录。",
    "market": "市场上下文与简报目录。",
    "data_quality": "预检、覆盖率与执行门禁目录。",
}

_REFERENCE_ROOTS: tuple[ContextHubReferenceRootSpec, ...] = (
    {
        "key": "training_runs",
        "path": "runtime_data/training_runs",
        "summary": "训练运行目录；保存每次 run 的 manifest 与产物明细。",
    },
    {
        "key": "trader_plans",
        "path": "reports/trader_plans",
        "summary": "每日计划目录；保存各 trader 每日正式计划落盘。",
    },
)

_REDLINES = (
    "context_hub 只是资料目录，不是正式交易事实。",
    "context_hub 只引用正式 SSOT，不复制正文，不重算指标。",
    "正式长期记忆主链固定为 facts -> review_case_pack -> review_memory / strategy_quality。",
    "paper / 训练解释 / 云端归因只能作为线索或附录，不能长成平行正式记忆出口。",
)

_RECOMMENDED_COMMANDS: tuple[ContextHubRecommendedCommand, ...] = (
    {
        "name": "build_context_hub_manifest",
        "purpose": "生成统一资料总目录与主题子索引。",
        "command": 'docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_context_hub_manifest.py"',
    },
    {
        "name": "build_evaluation_asset_manifest",
        "purpose": "生成统一评价 / 解释 / 长期记忆入口地图。",
        "command": 'docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_evaluation_asset_manifest.py"',
    },
    {
        "name": "build_cognitive_asset_manifest",
        "purpose": "生成认知层固定资产清单。",
        "command": 'docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_cognitive_asset_manifest.py"',
    },
    {
        "name": "build_rl_attribution",
        "purpose": "生成 RL 归因只读摘要。",
        "command": 'docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_rl_attribution.py"',
    },
    {
        "name": "build_profit_path_diagnostics",
        "purpose": "生成赚钱链条诊断只读快照。",
        "command": 'docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_profit_path_diagnostics.py"',
    },
)


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _path_updated_at(path: Path) -> str:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).replace(microsecond=0).isoformat()
    except (OSError, ValueError, OverflowError):
        return ""


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> object | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, (dict, list)) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _extract_as_of_date(payload: object | None) -> str:
    if isinstance(payload, list):
        for item in reversed(payload):
            extracted = _extract_as_of_date(item)
            if extracted:
                return extracted
        return ""
    if not isinstance(payload, dict):
        return ""
    case_meta = payload.get("case_meta")
    if isinstance(case_meta, dict) and case_meta.get("as_of_date"):
        return str(case_meta.get("as_of_date") or "")
    review_request = payload.get("review_request")
    if isinstance(review_request, dict) and review_request.get("as_of_date"):
        return str(review_request.get("as_of_date") or "")
    inputs = payload.get("inputs")
    if isinstance(inputs, dict) and inputs.get("as_of_date"):
        return str(inputs.get("as_of_date") or "")
    current = payload.get("current")
    if isinstance(current, dict):
        metadata = current.get("metadata")
        if isinstance(metadata, dict) and metadata.get("manifest_as_of_date"):
            return str(metadata.get("manifest_as_of_date") or "")
    if payload.get("manifest_as_of_date"):
        return str(payload.get("manifest_as_of_date") or "")
    if payload.get("latest_trade_date"):
        return str(payload.get("latest_trade_date") or "")
    if payload.get("data_window_end"):
        return str(payload.get("data_window_end") or "")
    paper = payload.get("paper")
    if isinstance(paper, dict) and paper.get("window_end"):
        return str(paper.get("window_end") or "")
    return str(
        payload.get("as_of_date")
        or payload.get("window_end")
        or payload.get("batch_as_of_date")
        or ""
    )


def _extract_window_end(payload: object | None) -> str:
    if isinstance(payload, list):
        for item in reversed(payload):
            extracted = _extract_window_end(item)
            if extracted:
                return extracted
        return ""
    if not isinstance(payload, dict):
        return ""
    paper = payload.get("paper")
    if isinstance(paper, dict) and paper.get("window_end"):
        return str(paper.get("window_end") or "")
    review_request = payload.get("review_request")
    if isinstance(review_request, dict) and review_request.get("window_end"):
        return str(review_request.get("window_end") or "")
    recent_window = payload.get("recent_window")
    if isinstance(recent_window, dict) and recent_window.get("window_end"):
        return str(recent_window.get("window_end") or "")
    offline_eval = payload.get("offline_eval")
    if isinstance(offline_eval, dict) and offline_eval.get("window_end"):
        return str(offline_eval.get("window_end") or "")
    policy_tuning = payload.get("policy_tuning")
    if isinstance(policy_tuning, dict) and policy_tuning.get("window_end"):
        return str(policy_tuning.get("window_end") or "")
    if payload.get("window_end_latest"):
        return str(payload.get("window_end_latest") or "")
    return str(payload.get("window_end") or payload.get("as_of_date") or "")


def _payload_kind(payload: object | None) -> str:
    if isinstance(payload, dict):
        return "object"
    if isinstance(payload, list):
        return "list"
    return "missing"


def _build_assets(input_root: Path) -> tuple[list[ContextHubAssetRow], list[str], dict[str, str | None], str]:
    assets: list[ContextHubAssetRow] = []
    missing_required_assets: list[str] = []
    input_sources: dict[str, str | None] = {}
    resolved_as_of_date = ""

    for spec in _ASSET_SPECS:
        snapshot_path = input_root / spec["snapshot_path"]
        history_spec = spec.get("history_dir")
        history_dir = (input_root / history_spec) if isinstance(history_spec, Path) else None
        payload = _try_read_json(snapshot_path)
        exists = isinstance(payload, (dict, list))
        as_of_date = _extract_as_of_date(payload)
        window_end = _extract_window_end(payload)
        if not resolved_as_of_date and as_of_date:
            resolved_as_of_date = as_of_date
        descriptor: ContextHubAssetRow = {
            "key": spec["key"],
            "topic": spec["topic"],
            "priority": int(spec["priority"]),
            "required": bool(spec["required"]),
            "exists": exists,
            "snapshot_path": snapshot_path.as_posix(),
            "history_dir": history_dir.as_posix() if history_dir is not None else "",
            "summary": spec["summary"],
            "as_of_date": as_of_date,
            "window_end": window_end,
            "updated_at": _path_updated_at(snapshot_path) if exists else "",
            "payload_kind": _payload_kind(payload),
            "file_size_bytes": snapshot_path.stat().st_size if exists else 0,
            "tags": list(spec["tags"]),
            "upstream_ssot": list(spec["upstream_ssot"]),
            "rootcause_layers": [str(item) for item in spec.get("rootcause_layers", []) if str(item).strip()],
        }
        assets.append(descriptor)
        input_sources[str(spec["key"])] = snapshot_path.as_posix() if exists else None
        if bool(spec["required"]) and not exists:
            missing_required_assets.append(str(spec["key"]))
    return assets, missing_required_assets, input_sources, resolved_as_of_date


def _build_topic_payloads(
    *,
    assets: list[ContextHubAssetRow],
    input_root: Path,
    output_root: Path,
    as_of_date: str,
) -> list[ContextHubTopicPayload]:
    assets_by_topic: dict[str, list[ContextHubAssetRow]] = {topic: [] for topic in _TOPIC_ORDER}
    for asset in assets:
        topic = asset["topic"]
        if topic in assets_by_topic:
            assets_by_topic[topic].append(asset)

    topic_payloads: list[ContextHubTopicPayload] = []
    for topic in _TOPIC_ORDER:
        topic_assets = sorted(assets_by_topic.get(topic) or [], key=lambda item: item["priority"])
        index_path = output_root / topic / f"{topic}_index_last.json"
        history_dir = output_root / topic / f"{topic}_index_history"
        topic_payloads.append(
            {
                "schema_version": TOPIC_SCHEMA_VERSION,
                "generated_at": _utc_now_iso(),
                "topic": topic,
                "summary": _TOPIC_SUMMARIES.get(topic, ""),
                "read_only": True,
                "input_root": input_root.as_posix(),
                "output_root": output_root.as_posix(),
                "as_of_date": as_of_date,
                "index_path": index_path.as_posix(),
                "asset_count": len(topic_assets),
                "available_asset_count": sum(1 for item in topic_assets if item["exists"]),
                "latest_asset_updated_at": max((item["updated_at"] for item in topic_assets), default=""),
                "assets": topic_assets,
                "_history_dir": history_dir.as_posix(),
                "note": "该主题索引只做资料目录与元数据汇总，不复制正文，不重算正式指标。",
            }
        )
    return topic_payloads


def generate_context_hub_manifest(
    *,
    input_root: str | Path = DEFAULT_INPUT_ROOT,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    write: bool = False,
) -> ContextHubManifestPayload:
    input_root_path = Path(input_root)
    output_root_path = Path(output_root)
    manifest_last = output_root_path / "manifest" / "context_hub_last.json"
    manifest_hist_dir = output_root_path / "manifest" / "context_hub_history"

    assets, missing_required_assets, input_sources, resolved_as_of_date = _build_assets(input_root_path)
    topic_payloads = _build_topic_payloads(
        assets=assets,
        input_root=input_root_path,
        output_root=output_root_path,
        as_of_date=resolved_as_of_date,
    )
    topic_indexes: list[ContextHubTopicIndexRow] = [
        {
            "topic": item["topic"],
            "summary": item["summary"],
            "index_path": item["index_path"],
            "asset_count": item["asset_count"],
            "available_asset_count": item["available_asset_count"],
            "latest_asset_updated_at": item["latest_asset_updated_at"],
        }
        for item in topic_payloads
    ]

    payload: ContextHubManifestPayload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ok" if not missing_required_assets else "missing_required_assets",
        "read_only": True,
        "input_root": input_root_path.as_posix(),
        "output_root": output_root_path.as_posix(),
        "as_of_date": resolved_as_of_date,
        "missing_required_assets": missing_required_assets,
        "topic_order": list(_TOPIC_ORDER),
        "topic_indexes": topic_indexes,
        "input_sources": input_sources,
        "assets": assets,
        "reference_roots": [
            {
                "key": item["key"],
                "path": item["path"],
                "summary": item["summary"],
                "exists": Path(item["path"]).exists(),
            }
            for item in _REFERENCE_ROOTS
        ],
        "recommended_commands": list(_RECOMMENDED_COMMANDS),
        "redlines": list(_REDLINES),
        "note": "该总目录只做资料目录与元数据汇总层，不负责分析决策，不是第二套正式评估或长期记忆。",
    }

    if write:
        _safe_write_json(manifest_last, payload)
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        _safe_write_json(manifest_hist_dir / f"{resolved_as_of_date or 'unknown'}__{stamp}.json", payload)
        for topic_payload in topic_payloads:
            history_dir = Path(topic_payload["_history_dir"])
            index_path = Path(topic_payload["index_path"])
            topic_output_payload = {
                key: value
                for key, value in topic_payload.items()
                if key != "_history_dir"
            }
            _safe_write_json(index_path, topic_output_payload)
            _safe_write_json(
                history_dir / f"{resolved_as_of_date or 'unknown'}__{stamp}.json",
                topic_output_payload,
            )

    return payload


__all__ = ["DEFAULT_INPUT_ROOT", "DEFAULT_OUTPUT_ROOT", "generate_context_hub_manifest"]
