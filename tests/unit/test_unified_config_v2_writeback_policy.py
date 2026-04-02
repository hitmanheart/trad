#!/usr/bin/env python3
"""UnifiedConfigManagerV2 writeback policy tests (SSOT + fail-fast)."""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from share.exceptions.core_exceptions import ConfigurationError


def test_import_is_lazy() -> None:
    """Importing config.unified_config_v2 must not eagerly load config files."""
    import config.unified_config_v2 as m

    m = importlib.reload(m)
    assert m._unified_config_manager._config is None

    cfg = m.get_unified_config()
    assert cfg is not None


def test_save_config_fail_fast_for_overlay_keys(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """save_config() must refuse when caller staged overlay-only keys via set_config()."""
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("TRAD_CONFIG_DIR", str(tmp_path))

    from config.unified_config_v2 import config_manager

    config_manager.reload_config()
    config_manager.set_config("visualization.enabled", True)

    with pytest.raises(ConfigurationError):
        config_manager.save_config()


def test_save_config_persists_main_ssot_keys(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Main SSOT keys should be persisted when explicitly saved."""
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("TRAD_CONFIG_DIR", str(tmp_path))

    from config.unified_config_v2 import config_manager

    config_manager.reload_config()
    config_manager.set_config("risk_management.max_daily_loss", 0.07)
    config_manager.save_config()

    saved = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert saved["risk_management"]["max_daily_loss"] == 0.07
