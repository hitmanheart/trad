"""
文件路径：tests/contracts/test_config_cache_governance_contract.py
文件名：test_config_cache_governance_contract.py
文件职责：锁定配置缓存治理的 Phase 1 契约，防止未来新增散落私有配置缓存或破坏统一配置懒加载语义。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest

import config.unified_config_v2 as m

REPO_ROOT = Path(__file__).resolve().parents[2]

ALLOWED_PRIVATE_CONFIG_CACHE_FILES = {
    "config/time_window_config.py",
}


def _reset_unified_config_manager_state(manager: m.UnifiedConfigManagerV2) -> None:
    manager._config = None
    manager._config_data = None
    manager._main_config_data = None
    manager._main_config_path = None
    manager._dirty_non_persistable_paths = set()


def _new_unified_config_manager() -> m.UnifiedConfigManagerV2:
    return cast(m.UnifiedConfigManagerV2, cast(Any, m.UnifiedConfigManagerV2)())


def test_unified_config_system_getter_is_lazy_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = _new_unified_config_manager()
    original_load_config = m.UnifiedConfigManagerV2._load_config
    calls = {"count": 0}

    def wrapped(self: m.UnifiedConfigManagerV2) -> None:
        calls["count"] += 1
        original_load_config(self)

    _reset_unified_config_manager_state(manager)
    monkeypatch.setattr(m.UnifiedConfigManagerV2, "_load_config", wrapped)

    cfg_one = manager.get_system_config()
    cfg_two = manager.get_system_config()

    assert calls["count"] == 1
    assert cfg_one is cfg_two


def test_unified_config_reload_rebuilds_typed_config_snapshot() -> None:
    manager = _new_unified_config_manager()

    _reset_unified_config_manager_state(manager)
    cfg_one = manager.get_system_config()
    manager.reload_config()
    cfg_two = manager.get_system_config()

    assert cfg_one is not cfg_two


def test_get_raw_config_data_returns_defensive_copy() -> None:
    raw_one = m.get_raw_config_data()
    system_one = raw_one.get("system")
    assert isinstance(system_one, dict)
    expected_log_level = system_one.get("log_level")

    system_one["log_level"] = "__mutated_for_test__"
    raw_two = m.get_raw_config_data()
    system_two = raw_two.get("system")
    assert isinstance(system_two, dict)

    assert system_two.get("log_level") == expected_log_level


def test_private_config_cache_files_are_allowlisted_only() -> None:
    source_roots = [
        "config",
        "zinfra",
        "zservices",
        "zui",
        "zcore",
        "share",
        "strategies",
        "trad_data",
    ]

    hits: set[str] = set()
    for root in source_roots:
        root_path = REPO_ROOT / root
        if not root_path.exists():
            continue
        for path in root_path.rglob("*.py"):
            text = path.read_text(encoding="utf-8", errors="ignore")
            if "_config_cache" in text:
                hits.add(path.relative_to(REPO_ROOT).as_posix())

    assert hits == ALLOWED_PRIVATE_CONFIG_CACHE_FILES


def test_config_cache_governance_doc_is_linked_from_main_indexes() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    project_contracts = (REPO_ROOT / "docs/architecture/PROJECT_CONTRACTS.md").read_text(
        encoding="utf-8"
    )
    governance_doc = REPO_ROOT / "docs/architecture/CONFIG_GOVERNANCE.md"
    governance_text = governance_doc.read_text(encoding="utf-8")

    assert governance_doc.exists() is True
    assert "配置缓存治理" in governance_text
    assert "docs/architecture/CONFIG_GOVERNANCE.md" in readme
    assert "docs/architecture/CONFIG_GOVERNANCE.md" in project_contracts
