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


_DEFAULT_TRADERS = ("stable", "trend", "opportunistic", "explorer")
_DELETED_PATHS = (
    "config/training_schedule_d2_action_probe_stable.json",
    "docs/howto/rl_d2_action_probe_stable.md",
    "tools/dev/run_d2_action_overnight_20260316.sh",
    "docs/howto/rl_opportunistic_algo_compare.md",
    "tools/run_rl_opportunistic_algo_compare.py",
)
_ACTIVE_DOCS = (
    "README.md",
    "docs/architecture/PROJECT_CONTRACTS.md",
    "docs/howto/rl_d2_action_tuning_stable_explorer.md",
)


def _read_text(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def test_deleted_d2_history_files_are_gone() -> None:
    for rel in _DELETED_PATHS:
        assert not Path(rel).exists(), f"deleted historical entry should stay removed: {rel}"


def test_deleted_d2_history_files_are_not_referenced_in_active_docs() -> None:
    deleted_markers = (
        "training_schedule_d2_action_probe_stable.json",
        "rl_d2_action_probe_stable.md",
        "run_d2_action_overnight_20260316.sh",
        "run_rl_opportunistic_algo_compare.py",
        "rl_opportunistic_algo_compare.md",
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


def test_production_code_keeps_stable_predict_action_as_legacy_moe_only() -> None:
    allowed_call_sites = {
        Path("strategies/moe/expert_models_stable.py"),
    }
    for path in list(Path("strategies").rglob("*.py")) + list(Path("zservices").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        has_predict_action_call = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if str(node.func.attr or "") == "predict_action":
                    has_predict_action_call = True
                    break
        if has_predict_action_call:
            assert path in allowed_call_sites, f"predict_action should stay legacy-moe-only: {path}"


def test_moe_package_keeps_stable_trader_import_only_in_stable_compat_expert() -> None:
    allowed_import_sites = {
        Path("strategies/moe/expert_models_stable.py"),
    }
    for path in Path("strategies/moe").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        has_stable_trader_import = False
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = str(node.module or "")
            names = {str(alias.name or "") for alias in (node.names or [])}
            if module == "strategies.ai_traders.trader_stable" and "StableTrader" in names:
                has_stable_trader_import = True
                break
        if has_stable_trader_import:
            assert path in allowed_import_sites, f"StableTrader import should stay moe-stable-only: {path}"


def test_moe_custom_expert_no_longer_falls_back_to_stable_compat_shell() -> None:
    from strategies.moe.expert_models_factory import CompatibilityExpert, ExpertModelFactory
    from strategies.moe.interfaces import ExpertType

    expert = ExpertModelFactory.create_expert(ExpertType.CUSTOM, {})

    assert isinstance(expert, CompatibilityExpert)
    assert not hasattr(expert, "stable_trader")
    assert str(expert.get_model_info().model_id) == "custom_compat"


def test_moe_explorer_expert_no_longer_falls_back_to_trend_shell() -> None:
    from strategies.moe.expert_models_factory import CompatibilityExpert, ExpertModelFactory
    from strategies.moe.interfaces import ExpertType

    expert = ExpertModelFactory.create_expert(ExpertType.EXPLORER, {})

    assert isinstance(expert, CompatibilityExpert)
    assert not hasattr(expert, "trend_window")
    assert str(expert.get_model_info().model_id) == "explorer_compat"


def test_readme_and_contracts_lock_default_mainline_boundary() -> None:
    readme = _read_text("README.md")
    contracts = _read_text("docs/architecture/PROJECT_CONTRACTS.md")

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
    assert "ExplorerTrader` 也已从 `BaseEnvTrader` 脱钩" in readme
    assert "`ExplorerTrader` 已不再继承 `BaseEnvTrader`" in contracts
    assert "`StableTrader` 类内不提供训练入口" in readme
    assert "`StableTrader` 类内不提供训练入口" in contracts
    assert "当前生产侧允许调用方仅剩 `strategies/moe/expert_models_stable.py`" in readme
    assert "当前生产侧允许调用方仅剩 `strategies/moe/expert_models_stable.py`" in contracts
    assert "`ExpertType.CUSTOM` 不再静默回退到 `StableExpert`" in readme
    assert "`ExpertType.CUSTOM` 不再静默回退到 `StableExpert`" in contracts
    assert "ExpertType.EXPLORER` 也不再静默回退到 `TrendExpert" in readme
    assert "`ExpertType.EXPLORER` 也不再静默回退到 `TrendExpert`" in contracts
    assert "默认优化状态也写死为：`baseline`" in contracts
    assert "不自动触发、不属于正式 scheduler 默认任务" in contracts


def test_default_training_schedule_keeps_four_traders_on_continuous_mainline() -> None:
    obj = json.loads(Path("config/training_schedule.json").read_text(encoding="utf-8"))
    for trader in _DEFAULT_TRADERS:
        node = obj.get(trader)
        assert isinstance(node, dict), f"missing default trader config: {trader}"
        assert str(node.get("action_space_family") or "") == "continuous_target_position"
        assert str(node.get("env_family") or "") == "seat_portfolio_v1"
        assert "optimization_lane" not in node, f"default schedule should not silently become research lane: {trader}"


def test_opportunistic_rl_mainline_is_locked_to_ppo() -> None:
    from zservices.training.rl_training_runtime import _select_algo

    meta: dict[str, object] = {}
    algo_cls, _ = _select_algo("opportunistic", meta)
    assert algo_cls.__name__ == "PPO"
    assert str(meta.get("algo_family_effective") or "") == "ppo"

    meta_override: dict[str, object] = {"algo_family_override": "a2c"}
    algo_cls_override, _ = _select_algo("opportunistic", meta_override)
    assert algo_cls_override.__name__ == "PPO"
    rejected = ((meta_override.get("algo_override_contract") or {}).get("rejected_overrides") or {})
    assert "algo_family_override" in rejected
    assert str(((rejected.get("algo_family_override") or {}).get("reason")) or "") == "opportunistic_locked_to_ppo"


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
