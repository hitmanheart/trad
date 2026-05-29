"""
文件路径: tests/unit/test_bootstrap_seed_policy.py
文件名: test_bootstrap_seed_policy.py
文件职责: 验证应用启动阶段全局随机种子解析策略的优先级与回退口径。
"""

from __future__ import annotations

from argparse import Namespace
from types import SimpleNamespace

import pytest

from zinfra.bootstrap_seed_policy import resolve_bootstrap_seed


def _args(*, cli: bool = False, mode: str = "backtest") -> Namespace:
    return Namespace(cli=cli, mode=mode)


def test_env_seed_has_highest_priority(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRAD_GLOBAL_SEED", "77")

    seed, source = resolve_bootstrap_seed(_args(cli=True, mode="training"))

    assert seed == 77
    assert source == "env:TRAD_GLOBAL_SEED"


def test_training_mode_prefers_training_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRAD_GLOBAL_SEED", raising=False)

    def fake_get_training_config() -> SimpleNamespace:
        return SimpleNamespace(environment={"seed": 123})

    def fake_get_system_config() -> SimpleNamespace:
        return SimpleNamespace(random_seed=42)

    monkeypatch.setattr(
        "config.unified_config_v2.get_training_config",
        fake_get_training_config,
    )
    monkeypatch.setattr(
        "config.unified_config_v2.get_system_config",
        fake_get_system_config,
    )

    seed, source = resolve_bootstrap_seed(_args(cli=True, mode="training"))

    assert seed == 123
    assert source == "config.training.environment.seed"


def test_training_mode_falls_back_to_system_seed_when_training_seed_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TRAD_GLOBAL_SEED", raising=False)

    def fake_get_training_config() -> SimpleNamespace:
        return SimpleNamespace(environment={})

    def fake_get_system_config() -> SimpleNamespace:
        return SimpleNamespace(random_seed=88)

    monkeypatch.setattr(
        "config.unified_config_v2.get_training_config",
        fake_get_training_config,
    )
    monkeypatch.setattr(
        "config.unified_config_v2.get_system_config",
        fake_get_system_config,
    )

    seed, source = resolve_bootstrap_seed(_args(cli=True, mode="training"))

    assert seed == 88
    assert source == "config.system.random_seed"


def test_non_training_mode_uses_system_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRAD_GLOBAL_SEED", raising=False)

    def fake_get_training_config() -> SimpleNamespace:
        return SimpleNamespace(environment={"seed": 999})

    def fake_get_system_config() -> SimpleNamespace:
        return SimpleNamespace(random_seed=66)

    monkeypatch.setattr(
        "config.unified_config_v2.get_training_config",
        fake_get_training_config,
    )
    monkeypatch.setattr(
        "config.unified_config_v2.get_system_config",
        fake_get_system_config,
    )

    seed, source = resolve_bootstrap_seed(_args(cli=False, mode="training"))

    assert seed == 66
    assert source == "config.system.random_seed"


def test_invalid_env_seed_falls_back_to_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRAD_GLOBAL_SEED", "bad_seed")

    def fake_get_training_config() -> SimpleNamespace:
        return SimpleNamespace(environment={"seed": 123})

    def fake_get_system_config() -> SimpleNamespace:
        return SimpleNamespace(random_seed=55)

    monkeypatch.setattr(
        "config.unified_config_v2.get_training_config",
        fake_get_training_config,
    )
    monkeypatch.setattr(
        "config.unified_config_v2.get_system_config",
        fake_get_system_config,
    )

    seed, source = resolve_bootstrap_seed(_args(cli=False, mode="backtest"))

    assert seed == 55
    assert source == "config.system.random_seed"


def test_config_error_uses_stable_fallback_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRAD_GLOBAL_SEED", raising=False)

    def fake_get_training_config() -> None:
        raise RuntimeError("config broken")

    def fake_get_system_config() -> None:
        raise RuntimeError("config broken")

    monkeypatch.setattr(
        "config.unified_config_v2.get_training_config",
        fake_get_training_config,
    )
    monkeypatch.setattr(
        "config.unified_config_v2.get_system_config",
        fake_get_system_config,
    )

    seed, source = resolve_bootstrap_seed(_args(cli=True, mode="training"))

    assert seed == 42
    assert source.startswith("fallback:42 (")
