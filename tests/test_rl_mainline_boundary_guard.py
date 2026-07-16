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
from collections.abc import Mapping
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
    "strategies/ai_traders/trader_stable.py",
    "strategies/ai_traders/trader_trend.py",
    "strategies/ai_traders/trader_opportunistic.py",
    "strategies/ai_traders/trader_explorer.py",
    "strategies/ai_traders/trader_runtime_base.py",
    "strategies/ai_traders/ai_base_trader.py",
    "strategies/ai_traders/expert_contracts.py",
    "strategies/ai_traders/trader_runtime_contracts.py",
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
            assert node.value is not None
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
        "trader_stable.py",
        "trader_trend.py",
        "trader_opportunistic.py",
        "trader_explorer.py",
    )
    for doc in _ACTIVE_DOCS:
        text = _read_text(doc)
        for marker in deleted_markers:
            assert marker not in text, f"active doc should not reference deleted historical entry: {doc} -> {marker}"


def test_strategies_package_no_longer_exports_evolution_manager() -> None:
    import strategies

    assert not hasattr(strategies, "EvolutionManager")
    assert "EvolutionManager" not in getattr(strategies, "__all__", [])


def test_strategies_package_and_registry_keep_deterministic_traders_removed() -> None:
    import strategies
    from strategies.ai_role_registry import ai_role_registry

    removed = ("StableTrader", "TrendTrader", "OpportunisticTrader", "ExplorerTrader")
    roles = ai_role_registry.get_all_roles()
    for name in removed:
        assert not hasattr(strategies, name)
        assert name not in getattr(strategies, "__all__", [])
        assert name not in roles


def test_strategies_package_does_not_export_legacy_base_env_trader() -> None:
    import strategies

    assert not hasattr(strategies, "BaseEnvTrader")
    assert "BaseEnvTrader" not in getattr(strategies, "__all__", [])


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

    config_governance = _read_text("docs/architecture/CONFIG_GOVERNANCE.md")
    for marker in (
        "training_performance_config.json",
        "training_data_cache.py",
        "safe_parallel_feature_calculator.py",
        "TrainingDataCache",
        "SafeParallelFeatureCalculator",
    ):
        assert marker not in config_governance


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


def test_legacy_trader_compatibility_modules_stay_deleted() -> None:
    removed = (
        "strategies/ai_traders/ai_base_trader.py",
        "strategies/ai_traders/expert_contracts.py",
        "strategies/ai_traders/trader_runtime_contracts.py",
    )
    for rel in removed:
        assert not Path(rel).exists(), f"deleted legacy trader compatibility module should stay removed: {rel}"


def test_moe_config_surfaces_stay_removed() -> None:
    config_obj = json.loads(Path("config/config.json").read_text(encoding="utf-8"))
    feature_flags = FEATURE_FLAGS_SAMPLE
    daily_workflow = DAILY_WORKFLOW_SAMPLE
    unified_src = _read_text("config/unified_config_v2.py")

    assert "moe" not in config_obj
    assert "moe_detailed" not in config_obj
    assert "moe_selector" not in feature_flags
    task_execution_config = daily_workflow.get("task_execution_config")
    assert isinstance(task_execution_config, Mapping)
    stock_selection_config = task_execution_config.get("stock_selection")
    assert isinstance(stock_selection_config, Mapping)
    assert "use_moe" not in stock_selection_config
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

    readme_markers = (
        "当前 RL 主线只按 `README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/RL_MAINLINE_GUIDE.md` 读取",
        "当前 RL 主线入口（重要）：`docs/architecture/RL_MAINLINE_GUIDE.md`",
        "README 不再展开逐轮实验流水",
        "unsupported 清单：旧 `trader_intended_target_position / urgency / trader_local_action_intent` 不再作为正式读板 fallback",
        "历史计划若只有旧字段必须显示为 `legacy_learning_intent_unsupported` 或等价缺口",
        "local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders",
    )
    for marker in readme_markers:
        assert marker in readme

    contracts_markers = (
        "stable/explorer` 的 D2 tuning 入口只允许作为人工研究入口",
        "历史 probe / 一次性夜跑脚本不得恢复为允许入口",
        "当前正式周训只认 4 个 trader 的 RL/LGBM 主链",
        "`strategies/moe`、历史随机演化训练壳、旧 RL adapter、trader 类内训练入口都已退出正式代码面",
        "正式训练主链的默认优化状态改为",
        "Step C 正式删除前系统级复核固定入口",
        "Step C 与五层职责迁移的关系（防误读）",
        "Step A-D 与 H0-H3 的推进关系",
        "posterior enforce 分层",
        "formal_evidence_summary.responsibility_layer_1_completion",
        "complete_all_five_layers_current_phase_readonly_overview",
        "formal_rl_mainline_change_allowed",
        "held_action_h3_independent_override_readiness",
        "rl_mainline_feedback_allowed=false",
        "4 个 trader 必须一齐启用或一齐不启用",
        "业务核心方法、训练入口、服务入口、CLI、读板、测试入口和 gate 口径必须一致",
        "共享 held 因子 + trader 个性化特征",
        "Step C 执行者只看 `apply_path`",
        "`apply_path=readonly_or_zero_behavior`",
        "`apply_path=bounded_responsibility_transfer`",
        "`apply_path=capital_behavior_change`",
        "不自动触发、不属于正式 scheduler 默认任务",
        "local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders",
        "旧 `trader_intended_target_position / urgency / trader_local_action_intent` 不再作为正式读板 fallback",
        "历史计划若只有旧字段必须显示为 `legacy_learning_intent_unsupported` 或等价缺口",
    )
    for marker in contracts_markers:
        assert marker in contracts

    rl_mainline_markers = (
        "当前正式主读字段是 `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders`",
        "不得恢复 legacy fallback",
    )
    for marker in rl_mainline_markers:
        assert marker in rl_mainline

    forbidden_doc_markers = (
        "local_fields_primary_legacy_fields_history_fallback",
        "keep_historical_fallback_only",
        "只作为历史计划、缓存计划、外部/手工读者 fallback",
        "sac_candidate",
    )
    for marker in forbidden_doc_markers:
        assert marker not in readme
        assert marker not in contracts
        assert marker not in rl_mainline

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
        text = _read_text(path)
        assert "sac_candidate" not in text
        if "_normalize_optimization_lane" in text:
            fn_src = _read_function_source(path, "_normalize_optimization_lane")
            assert 'return "baseline"' in fn_src


def test_default_training_schedule_keeps_four_traders_on_continuous_mainline() -> None:
    obj = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))
    approved_reward_packs = {
        "stable": "stable_reward_regression_v2",
        "trend": "trend_reward_regression_v1_1",
        "opportunistic": "opportunistic_reward_regression_v2a1",
        "explorer": "explorer_reward_regression_v1_2",
    }
    for trader in _DEFAULT_TRADERS:
        node = obj.get(trader)
        assert isinstance(node, dict), f"missing default trader config: {trader}"
        assert str(node.get("action_space_family") or "") == "continuous_target_position"
        assert str(node.get("env_family") or "") == "seat_portfolio_v1"
        assert str(node.get("optimization_lane") or "") == "reward_candidate"
        assert str(node.get("optimization_pack_id") or "") == approved_reward_packs[trader]


def test_opportunistic_rl_mainline_is_locked_to_ppo() -> None:
    fn_src = _read_function_source("zservices/training/rl_training_runtime.py", "_select_algo")

    assert 'if tt == "opportunistic":' in fn_src
    assert ("algo_cls = PPO" in fn_src) or ("algo_cls: type[BaseAlgorithm] = PPO" in fn_src)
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
