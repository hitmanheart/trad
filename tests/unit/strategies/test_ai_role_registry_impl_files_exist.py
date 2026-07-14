"""Regression test: ai_role_registry implementation_file paths should exist.

This avoids future documentation/introspection drift caused by renamed files.
"""

from __future__ import annotations

from pathlib import Path

from strategies.ai_role_registry import ai_role_registry


def test_ai_role_registry_implementation_files_exist() -> None:
    roles = ai_role_registry.get_all_roles()
    missing: list[tuple[str, str]] = []
    for _name, meta in roles.items():
        impl = str(meta.implementation_file or "").strip()
        if not impl:
            continue
        if not Path(impl).exists():
            missing.append((meta.name, impl))

    assert not missing, f"missing implementation_file(s): {missing}"


def test_deterministic_trader_entries_are_removed() -> None:
    roles = ai_role_registry.get_all_roles()
    for name in ("StableTrader", "TrendTrader", "OpportunisticTrader", "ExplorerTrader"):
        assert name not in roles
