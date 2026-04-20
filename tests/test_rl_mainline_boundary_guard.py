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

from tests.fixtures.moe_boundary_samples import DAILY_WORKFLOW_SAMPLE, FEATURE_FLAGS_SAMPLE


_DEFAULT_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_DELETED_PATHS = (
    "config/training_schedule_d2_action_probe_stable.json",
    "docs/howto/rl_d2_action_probe_stable.md",
    "docs/howto/rl_d2_2_sac_readiness_checklist.md",
    "tools/dev/run_d2_action_overnight_20260316.sh",
    "docs/howto/rl_opportunistic_algo_compare.md",
    "tools/run_rl_opportunistic_algo_compare.py",
    "strategies/rl_strategy_adapter.py",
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
    )
    for doc in _ACTIVE_DOCS:
        text = _read_text(doc)
        for marker in deleted_markers:
            assert marker not in text, f"active doc should not reference deleted historical entry: {doc} -> {marker}"


def test_strategies_package_no_longer_exports_evolution_manager() -> None:
    import strategies

    assert not hasattr(strategies, "EvolutionManager")
    assert "EvolutionManager" not in getattr(strategies, "__all__", [])


def test_rl_runtime_imports_legacy_single_symbol_env_via_explicit_legacy_module() -> None:
    tree = ast.parse(_read_text("zservices/training/rl_training_runtime.py"))

    import_from_hits: list[tuple[str, tuple[str, ...]]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            module = str(node.module or "")
            names = tuple(str(alias.name or "") for alias in (node.names or []))
            import_from_hits.append((module, names))

    assert (
        "strategies.ai_traders.trader_stable_legacy_env",
        ("TradingEnv",),
    ) in import_from_hits
    assert (
        "strategies.ai_traders.trader_stable",
        ("TradingEnv",),
    ) not in import_from_hits


def test_tests_prefer_explicit_legacy_env_module_for_trading_env() -> None:
    for path in Path("tests").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = str(node.module or "")
            names = {str(alias.name or "") for alias in (node.names or [])}
            assert not (
                module == "strategies.ai_traders.trader_stable" and "TradingEnv" in names
            ), f"tests should use explicit legacy env module: {path}"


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
    assert "trader_stable_legacy_env.py" in readme
    assert "trader_stable_legacy_env.py" in contracts
    assert "不再导出 `EvolutionManager`" in readme
    assert "停止导出 `EvolutionManager`" in contracts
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
    assert "不得仅凭 `local_shadow_passed=true` 正式删除 RL 输入字段" in contracts
    assert "`ready_for_formal_deletion=yes` 必须同时满足局部 shadow 稳定" in contracts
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
