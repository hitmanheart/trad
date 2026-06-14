"""
文件路径：tests/unit/zcore/test_indicator_provider_logging.py
文件名：test_indicator_provider_logging.py
文件职责：验证 IndicatorProvider 在预设加载失败时走正式日志而不是 stdout。
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock, patch

from zcore.indicators import indicator_provider as indicator_provider_module
from zcore.indicators.indicator_provider import IndicatorProvider


def test_load_presets_logs_warning_when_single_preset_load_fails(tmp_path: Path) -> None:
    (tmp_path / "broken.json").write_text("[]", encoding="utf-8")
    error = ValueError("bad preset")

    with (
        patch.object(IndicatorProvider, "_load_preset", side_effect=error),
        patch.object(indicator_provider_module.logger, "warning") as mock_warning,
    ):
        provider = IndicatorProvider(calculator=Mock(), config_dir=str(tmp_path))

    assert provider.list_presets() == []
    mock_warning.assert_called_once_with("加载预设 %s 失败: %s", "broken", error)
