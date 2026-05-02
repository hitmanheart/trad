"""
文件路径：tests/test_rl_mainline_boundary_guard.py
文件名：test_rl_mainline_boundary_guard.py
主要功能/职责：
- 以“轻锁边界、不锁细节”的方式保护 RL 当前正式主链口径：
  - 默认训练主链仍是 `config/training_schedule.json` 的 4 trader 连续动作入口；
  - `stable/explorer` 的 tuning 入口仍是人工研究入口，不是默认主链；
  - 已删除的历史 probe / 一次性夜跑脚本不应在活跃文档里复活。
"""

from __future__ import annotations

import ast
import json
from pathlib import Path

from tests.fixtures.moe_boundary_samples import (
    DAILY_WORKFLOW_SAMPLE,
    FEATURE_FLAGS_SAMPLE,
)

_DEFAULT_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_DELETED_PATHS = (
    "config/training_schedule_d2_action_probe_stable.json",
    "docs/howto/rl_d2_action_probe_stable.md",
    "docs/howto/rl_d2_2_sac_readiness_checklist.md",
    "tools/dev/run_d2_action_overnight_20260316.sh",
    "docs/howto/rl_opportunistic_algo_compare.md",
    "tools/run_rl_opportunistic_algo_compare.py",
    "strategies/rl_strategy_adapter.py",
    "strategies/ai_traders/reinforcement_learning.py",
    "strategies/ai_traders/trader_stable_legacy_env.py",
)
_ACTIVE_DOCS = (
    "README.md",
    "docs/architecture/PROJECT_CONTRACTS.md",
    "docs/howto/rl_d2_action_tuning_stable_explorer.md",
)


def _read_text(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def _read_module_tree(path: str) -> ast.Module:
    return ast.parse(_read_text(path))


def _read_top_level_literal(path: str, symbol: str):
    tree = _read_module_tree(path)
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == symbol:
                    return ast.literal_eval(node.value)
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == symbol:
            return ast.literal_eval(node.value)
    raise AssertionError(f"missing top-level symbol: {path} -> {symbol}")


def _read_function_source(path: str, function_name: str) -> str:
    text = _read_text(path)
    tree = ast.parse(text)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == function_name:
            segment = ast.get_source_segment(text, node)
            assert segment, f"unable to resolve source segment: {path} -> {function_name}"
            return segment
    raise AssertionError(f"missing function: {path} -> {function_name}")


def test_deleted_d2_history_files_are_gone() -> None:
    for rel in _DELETED_PATHS:
        assert not Path(rel).exists(), f"deleted historical entry should stay removed: {rel}"


def test_deleted_d2_history_files_are_not_referenced_in_active_docs() -> None:
    deleted_markers = (
        "training_schedule_d2_action_probe_stable.json",
        "rl_d2_action_probe_stable.md",
        "rl_d2_2_sac_readiness_checklist.md",
        "run_d2_action_overnight_20260316.sh",
        "run_rl_opportunistic_algo_compare.py",
        "rl_opportunistic_algo_compare.md",
        "rl_strategy_adapter.py",
        "reinforcement_learning.py",
    )
    for doc in _ACTIVE_DOCS:
        text = _read_text(doc)
        for marker in deleted_markers:
            assert marker not in text, f"active doc should not reference deleted historical entry: {doc} -> {marker}"


def test_strategies_package_no_longer_exports_evolution_manager() -> None:
    import strategies

    assert not hasattr(strategies, "EvolutionManager")
    assert "EvolutionManager" not in getattr(strategies, "__all__", [])


def test_deleted_ai_evolutionary_framework_stays_out_of_public_surfaces() -> None:
    import strategies

    assert not Path("strategies/ai_traders/ai_evolutionary_framework.py").exists()
    assert not hasattr(strategies, "AIEvolutionaryFramework")
    assert "AIEvolutionaryFramework" not in getattr(strategies, "__all__", [])

    introspector_src = _read_text("zcore/introspection/system_introspector.py")
    assert "AIEvolutionaryFramework" not in introspector_src


def test_legacy_training_performance_helpers_stay_out_of_public_surfaces() -> None:
    inactive_paths = (
        "strategies/ai_traders/training_data_cache.py",
        "strategies/ai_traders/safe_parallel_feature_calculator.py",
        "config/training_performance_config.json",
    )

    for rel in inactive_paths:
        assert not Path(rel).exists()

    config_inventory = _read_text("docs/architecture/CONFIG_INVENTORY.md")
    for marker in (
        "training_performance_config.json",
        "training_data_cache.py",
        "safe_parallel_feature_calculator.py",
        "TrainingDataCache",
        "SafeParallelFeatureCalculator",
    ):
        assert marker not in config_inventory


def test_rl_runtime_factory_no_longer_constructs_legacy_single_symbol_env() -> None:
    runtime_src = _read_text("zservices/training/rl_training_runtime.py")
    fn_src = _read_function_source(
        "zservices/training/rl_training_runtime.py",
        "_instantiate_training_env_from_factory_config",
    )

    assert "class _MultiSymbolTradingEnv" not in runtime_src
    assert "_SeatPortfolioEnv(**kwargs)" in fn_src
    assert "_MultiSymbolTradingEnv(**kwargs)" not in fn_src
    assert "legacy_training_env_family_retired" in fn_src


def test_rl_runtime_env_family_default_is_seat_and_unknown_is_fail_fast() -> None:
    fn_src = _read_function_source(
        "zservices/training/rl_training_runtime_observation.py",
        "_normalize_env_family_id",
    )

    assert "return _SEAT_ENV_FAMILY_ID" in fn_src
    assert "unsupported_env_family" in fn_src
    assert "or _LEGACY_ENV_FAMILY_ID" not in fn_src


def test_production_code_no_longer_calls_stable_predict_action() -> None:
    for path in list(Path("strategies").rglob("*.py")) + list(Path("zservices").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        has_predict_action_call = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if str(node.func.attr or "") == "predict_action":
                    has_predict_action_call = True
                    break
        assert not has_predict_action_call, f"predict_action call should stay removed from production code: {path}"


def test_production_code_no_longer_imports_strategies_moe() -> None:
    for path in list(Path("strategies").rglob("*.py")) + list(Path("zservices").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert "strategies.moe" not in text, f"production code should stay detached from strategies.moe: {path}"


def test_production_code_no_longer_imports_rl_strategy_adapter() -> None:
    for path in list(Path("strategies").rglob("*.py")) + list(Path("zservices").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert "rl_strategy_adapter" not in text, f"production code should stay detached from retired rl_strategy_adapter: {path}"


def test_moe_package_directory_stays_removed() -> None:
    assert not Path("strategies/moe").exists()


def test_moe_dead_runtime_modules_stay_deleted() -> None:
    removed = (
        "strategies/moe/gating_network.py",
        "strategies/moe/moe_coordinator.py",
        "strategies/moe/moe_metrics_collector.py",
    )
    for rel in removed:
        assert not Path(rel).exists(), f"deleted MoE runtime module should stay removed: {rel}"


def test_moe_dead_training_modules_stay_deleted() -> None:
    explicit_removed = ("strategies/moe/feature_builder.py",)
    for rel in explicit_removed:
        assert not Path(rel).exists(), f"deleted MoE training residual should stay removed: {rel}"

    assert not list(Path("strategies").glob("moe/moe_training_engine*.py")), "deleted MoE training engine modules should stay removed"


def test_moe_expert_compat_modules_stay_deleted() -> None:
    removed = (
        "strategies/moe/expert_models.py",
        "strategies/moe/expert_models_base.py",
        "strategies/moe/expert_models_factory.py",
        "strategies/moe/expert_models_stable.py",
        "strategies/moe/expert_models_trend.py",
        "strategies/moe/expert_models_opportunistic.py",
    )
    for rel in removed:
        assert not Path(rel).exists(), f"deleted MoE expert compat module should stay removed: {rel}"


def test_trader_expert_contracts_stay_local_to_ai_traders() -> None:
    assert Path("strategies/ai_traders/expert_contracts.py").exists()
    ai_base_trader_text = _read_text("strategies/ai_traders/ai_base_trader.py")
    assert "from strategies.ai_traders.expert_contracts import (" in ai_base_trader_text
    assert "from strategies.moe.interfaces import (" not in ai_base_trader_text


def test_moe_config_surfaces_stay_removed() -> None:
    config_obj = json.loads(Path("config/config.json").read_text(encoding="utf-8"))
    feature_flags = FEATURE_FLAGS_SAMPLE
    daily_workflow = DAILY_WORKFLOW_SAMPLE
    unified_src = _read_text("config/unified_config_v2.py")

    assert "moe" not in config_obj
    assert "moe_detailed" not in config_obj
    assert "moe_selector" not in feature_flags
    assert "use_moe" not in ((daily_workflow.get("task_execution_config") or {}).get("stock_selection") or {})
    assert "def get_moe_config(" not in unified_src
    assert "def get_moe_detailed_config(" not in unified_src
    assert "def update_moe_role_config(" not in unified_src


def test_scheduler_no_longer_persists_moe_shadow_snapshot() -> None:
    text = _read_text("zservices/jobs/data_update_scheduler/scheduler_stock_selection.py")

    assert "stock_selection_moe_shadow_history" not in text
    assert "stock_selection_moe_shadow_snapshot_path" not in text


def test_readme_and_contracts_lock_default_mainline_boundary() -> None:
    readme = _read_text("README.md")
    contracts = _read_text("docs/architecture/PROJECT_CONTRACTS.md")
    rl_mainline = _read_text("docs/architecture/RL_MAINLINE_GUIDE.md")

    assert "正式默认只认" in readme
    assert "人工研究入口" in readme
    assert "硬拒绝 `single_symbol_episode_v1`" in readme
    assert "legacy_env_family_not_allowed_for_formal_schedule" in contracts
    assert "正式 runtime 当前不再引用旧单标的 Env" in readme
    assert "正式 runtime 当前不再引用旧单标的 Env" in contracts
    assert "不再导出 `EvolutionManager`" in readme
    assert "停止导出 `EvolutionManager`" in contracts
    assert "历史随机演化训练壳已物理删除" in readme
    assert "历史随机演化训练壳当前已物理删除" in contracts
    assert "不靠 4 个 trader 共同继承 `BaseEnvTrader`" in readme
    assert "BaseEnvTrader` 仅允许继续充当 `legacy_compatibility_base`" in contracts
    assert "formal_runtime_surface=signal_and_learning_fields_only" in contracts
    assert "StableTrader` 也已从 `BaseEnvTrader` 脱钩" in readme
    assert "`StableTrader` 也已不再继承 `BaseEnvTrader`" in contracts
    assert "`StableTrader` 类内不提供训练入口" in readme
    assert "`StableTrader` 类内不提供训练入口" in contracts
    assert "predict_action(...)` 兼容壳已退役删除" in readme
    assert "predict_action(...)` 兼容壳已退役删除" in contracts
    assert "便捷 helper 与 `strategies/stock_selector_moe.py::update_moe_rollout_percentage` 当前已退役删除" in contracts
    assert "不再暴露 `use_moe` 这类配置开关" in readme
    assert "历史 `strategies/moe` 目录也已彻底退出正式代码面" in readme
    assert "`strategies/ai_traders/expert_contracts.py`" in readme
    assert "`strategies/moe` 目录当前已完全退出正式代码面" in contracts
    assert "`strategies/ai_traders/expert_contracts.py`" in contracts
    assert "`config/config.json` 不再保留 `moe / moe_detailed`" in readme
    assert "Step C 正式删除前系统级复核固定入口" in contracts
    assert "Step C 与五层职责迁移的关系（防误读）" in contracts
    assert "Step A-D 与 H0-H3 的推进关系" in contracts
    assert "posterior enforce 分层" in contracts
    assert "formal_evidence_summary.responsibility_layer_1_completion" in contracts
    assert "trading_plan_brief_last.json.responsibility_layer_1_completion" in contracts
    assert "review_case_pack_last.json.governance_summary.responsibility_layer_1_completion" in contracts
    assert "complete_readonly_selector_responsibility_strict_money_split" in contracts
    assert "formal_evidence_summary.responsibility_layer_1_capability_handoff" in contracts
    assert "trading_plan_brief_last.json.responsibility_layer_1_capability_handoff" in contracts
    assert "review_case_pack_last.json.governance_summary.responsibility_layer_1_capability_handoff" in contracts
    assert "ready_for_selector_repair_plan_readonly" in contracts
    assert "不得新增脚本、不得新增独立 latest/history" in contracts
    assert "stable` 当前已证伪方向" in contracts
    assert "selector_stable_compounding_consistency_v1" in contracts
    assert "label_domain only" in contracts
    assert "5d=0.10 / 10d=0.20 / 20d=0.35 / 60d=0.35" in contracts
    assert "stable_minus_crash_tail_v2" in contracts
    assert "formal_preset_trainable_by_default" in contracts
    assert "formal_evidence_summary.responsibility_layer_2_completion" in contracts
    assert "trading_plan_brief_last.json.responsibility_layer_2_completion" in contracts
    assert "review_case_pack_last.json.governance_summary.responsibility_layer_2_completion" in contracts
    assert "complete_h0_to_h2_readonly_assist_h3_frozen" in contracts
    assert "formal_evidence_summary.responsibility_layer_3_completion" in contracts
    assert "trading_plan_brief_last.json.responsibility_layer_3_completion" in contracts
    assert "review_case_pack_last.json.governance_summary.responsibility_layer_3_completion" in contracts
    assert "complete_readonly_posterior_confidence_strict_enforce_split" in contracts
    assert "formal_evidence_summary.responsibility_layer_4_completion" in contracts
    assert "trading_plan_brief_last.json.responsibility_layer_4_completion" in contracts
    assert "review_case_pack_last.json.governance_summary.responsibility_layer_4_completion" in contracts
    assert "complete_readonly_team_coordination_strict_apply_split" in contracts
    assert "formal_evidence_summary.responsibility_layer_5_completion" in contracts
    assert "trading_plan_brief_last.json.responsibility_layer_5_completion" in contracts
    assert "review_case_pack_last.json.governance_summary.responsibility_layer_5_completion" in contracts
    assert "complete_rl_retention_boundary_readonly" in contracts
    assert "formal_evidence_summary.responsibility_layers_completion_overview" in contracts
    assert "trading_plan_brief_last.json.responsibility_layers_completion_overview" in contracts
    assert "review_case_pack_last.json.governance_summary.responsibility_layers_completion_overview" in contracts
    assert "complete_all_five_layers_current_phase_readonly_overview" in contracts
    assert "不得新增脚本" in contracts
    assert "不得新增独立 latest/history" in contracts
    assert "formal_rl_mainline_change_allowed" in contracts
    assert "local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler" in contracts
    assert "local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders" in readme
    assert "local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders" in contracts
    assert "旧 `trader_intended_target_position / urgency / trader_local_action_intent` 不再作为正式读板 fallback" in readme
    assert "旧 `trader_intended_target_position / urgency / trader_local_action_intent` 不再作为正式读板 fallback" in contracts
    assert "历史计划若只有旧字段必须显示为 `legacy_learning_intent_unsupported` 或等价缺口" in readme
    assert "历史计划若只有旧字段必须显示为 `legacy_learning_intent_unsupported` 或等价缺口" in contracts
    assert "local_fields_primary_legacy_fields_history_fallback" not in readme
    assert "local_fields_primary_legacy_fields_history_fallback" not in contracts
    assert "keep_historical_fallback_only" not in readme
    assert "keep_historical_fallback_only" not in contracts
    assert "只作为历史计划、缓存计划、外部/手工读者 fallback" not in readme
    assert "只作为历史计划、缓存计划、外部/手工读者 fallback" not in contracts
    assert "`H3 independent_override` 实施工作项" in contracts
    assert "held_action_h3_independent_override_readiness" in contracts
    assert "held_quality_for_team_gate_shadow" in contracts
    assert "formal_evidence_summary.held_action_h3_stage_completion" in contracts
    assert "trading_plan_brief_last.json.held_action_h3_stage_completion" in contracts
    assert "review_case_pack_last.json.governance_summary.held_action_h3_stage_completion" in contracts
    assert "complete_readonly_h3_research_scaffold_formal_override_frozen" in contracts
    assert "rl_mainline_feedback_allowed=false" in contracts
    assert "4 个 trader 必须一齐启用或一齐不启用" in contracts
    assert "same_direction_rate / conflict_rate` 只表示监督式 held 建议与“当前正式计划原始 held 方向”的相容性/冲突度" in contracts
    assert "不能作为放行 H3、RL 训练或 Team Gate 正式权重的证据" in contracts
    assert "get_held_action_rl_feedback_policy_contract()" in contracts
    assert "policy_id=forbid_direct_feedback_except_auxiliary_context_experiment" in contracts
    assert "仅显式 `research_mode=auxiliary_context_experiment` 的只读研究上下文" in contracts
    assert "业务核心方法、训练入口、服务入口、CLI、读板、测试入口和 gate 口径必须一致" in contracts
    assert "共享 held 因子 + trader 个性化特征" in contracts
    assert "Step C 执行者只看 `apply_path`" in contracts
    assert "`apply_path=readonly_or_zero_behavior`" in contracts
    assert "`apply_path=bounded_responsibility_transfer`" in contracts
    assert "`apply_path=capital_behavior_change`" in contracts
    assert "旧公开字段 `capability_migration_ready / zero_behavior_apply_allowed / formal_behavior_apply_allowed / money_gate_status` 不再出现在 `rl_step_c_next_apply_candidate` 正式摘要" in contracts
    assert "`apply_path=readonly_or_zero_behavior` 只代表输入瘦身或旧解释字段退场" in contracts
    assert "`apply_path=bounded_responsibility_transfer` 代表有界职责迁移" in contracts
    assert "不得仅凭 `local_shadow_passed=true` 正式删除 RL 输入字段" in contracts
    assert "`apply_path=capital_behavior_change` 代表真钱行为变化" in contracts
    assert "Step C / RL 减负评审不得直接复用这道真钱仓位严门" in contracts
    assert "当前没有正式 `H4` 定义" in contracts
    assert "按固定隔离目录重放 `candidate_lane` 的审批专用隔离证据" in contracts
    assert "不得置空候选池，不得把有票可看的状态打成 `no_active_symbols_for_rl_serving`" in contracts
    assert "阶段 7 RL 职责收口准入固定入口" in contracts
    assert "`rl_feedback_policy=readonly_shadow_only` 时，不得把阶段 7 解释成 RL 正式缩责已经完成" in contracts
    assert "不得改默认 `reward / observation / serving`" in contracts
    assert "不得新建第二套 `promotion_evidence / profit_path_diagnostics / RL 评分中心`" in contracts
    assert "`strategies/moe/gating_network.py`、`strategies/moe/moe_coordinator.py` 与 `strategies/moe/moe_metrics_collector.py` 当前已物理删除" in contracts
    assert "`strategies/moe/__init__.py` 与 `strategies/moe/interfaces.py` 当前也已物理删除" in contracts
    assert "`config/config.json` 当前不再保留 `moe / moe_detailed`" in contracts
    assert "`scheduler` 也不再写独立 `stock_selection_moe_shadow_history / stock_selection_moe_shadow_snapshot_path` 留痕" in readme
    assert "不再写独立 `stock_selection_moe_shadow_history` / `stock_selection_moe_shadow_snapshot_path` 留痕" in contracts
    assert "正式只走传统规则 / 监督学习 / `LGBMRanker` 选股主链" in readme
    assert "`strategies/stock_selector_moe.py` 当前正式只保留传统规则 / 监督学习 / `LGBMRanker` 选股主链" in contracts
    assert "默认优化状态也写死为：`baseline`" in contracts
    assert "不自动触发、不属于正式 scheduler 默认任务" in contracts
    assert "sac_candidate" not in readme
    assert "sac_candidate" not in contracts
    assert "sac_candidate" not in rl_mainline


def test_rl_mainline_observation_and_serving_do_not_consume_held_feedback() -> None:
    forbidden_markers = (
        "held_action_score",
        "held_action_formal_candidate_evidence",
        "held_action_h3_independent_override_readiness",
        "held_quality_for_team_gate_shadow",
    )
    rl_mainline_files = (
        "zservices/training/rl_training_runtime_observation.py",
        "zservices/training/rl_serving_runtime_observation.py",
        "zservices/training/rl_serving_runtime.py",
    )

    for path in rl_mainline_files:
        text = _read_text(path)
        for marker in forbidden_markers:
            assert marker not in text, f"held feedback should not enter RL mainline surface: {path} -> {marker}"


def test_training_entry_no_longer_accepts_sac_candidate_lane() -> None:
    schedule_lanes = _read_top_level_literal("tools/run_rl_training_from_schedule.py", "_OPTIMIZATION_LANES")
    runtime_labels = _read_top_level_literal("zservices/training/rl_training_runtime.py", "_OPTIMIZATION_LANE_LABELS")
    snapshot_labels = _read_top_level_literal(
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py",
        "_OPTIMIZATION_LANE_LABELS",
    )

    assert schedule_lanes == {"baseline", "algo_tune", "reward_candidate"}
    assert set(runtime_labels) == {"baseline", "algo_tune", "reward_candidate"}
    assert set(snapshot_labels) == {"baseline", "algo_tune", "reward_candidate"}
    assert "sac_candidate" not in schedule_lanes
    assert "sac_candidate" not in runtime_labels
    assert "sac_candidate" not in snapshot_labels

    for path in (
        "tools/run_rl_training_from_schedule.py",
        "zservices/training/rl_training_runtime.py",
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py",
    ):
        fn_src = _read_function_source(path, "_normalize_optimization_lane")
        assert 'return "baseline"' in fn_src
        assert "sac_candidate" not in fn_src


def test_default_training_schedule_keeps_four_traders_on_continuous_mainline() -> None:
    obj = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))
    for trader in _DEFAULT_TRADERS:
        node = obj.get(trader)
        assert isinstance(node, dict), f"missing default trader config: {trader}"
        assert str(node.get("action_space_family") or "") == "continuous_target_position"
        assert str(node.get("env_family") or "") == "seat_portfolio_v1"
        assert "optimization_lane" not in node, f"default schedule should not silently become research lane: {trader}"


def test_opportunistic_rl_mainline_is_locked_to_ppo() -> None:
    fn_src = _read_function_source("zservices/training/rl_training_runtime.py", "_select_algo")

    assert 'if tt == "opportunistic":' in fn_src
    assert 'algo_cls = PPO' in fn_src
    assert '"ent_coef": 0.02' in fn_src
    assert 'algo_family_override != "ppo"' in fn_src
    assert 'reason="opportunistic_locked_to_ppo"' in fn_src


def test_tuning_schedule_remains_manual_research_entry() -> None:
    obj = json.loads(
        Path("config/training_schedule_d2_action_tuning_stable_explorer.json").read_text(encoding="utf-8")
    )
    baseline_keys = ("stable_d2_cont_control", "explorer_d2_cont_control")
    tune_keys = ("stable_d2_cont_tune_v1", "explorer_d2_cont_tune_v1")

    for key in baseline_keys + tune_keys:
        node = obj.get(key)
        assert isinstance(node, dict), f"missing tuning schedule entry: {key}"
        assert str(node.get("frequency") or "") == "manual"
        assert str(node.get("action_space_family") or "") == "continuous_target_position"

    for key in baseline_keys:
        assert str((obj.get(key) or {}).get("optimization_lane") or "baseline") == "baseline"
    for key in tune_keys:
        assert str((obj.get(key) or {}).get("optimization_lane") or "") == "algo_tune"
