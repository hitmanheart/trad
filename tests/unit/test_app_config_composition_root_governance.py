"""文件路径: tests/unit/test_app_config_composition_root_governance.py
文件名: test_app_config_composition_root_governance.py
文件职责: 保护 AppConfig 组合根注册边界，避免跨层注册逻辑再次散落。
"""

from unittest.mock import Mock, patch

from zinfra.app_config import AppConfig


def test_app_config_cross_layer_registration_is_centralized() -> None:
    """AppConfig 的跨层注册应集中到单一私有入口。"""
    app_config = AppConfig(Mock())

    with (
        patch.object(app_config, "_register_indicator_calculators") as register_indicators,
        patch.object(app_config, "_register_market_env_judge") as register_market_env,
    ):
        app_config._register_cross_layer_services({"indicators": {"cache_enabled": False}})

    register_indicators.assert_called_once_with({"cache_enabled": False})
    register_market_env.assert_called_once_with()


def test_app_config_market_env_registration_uses_composition_root() -> None:
    """市场环境服务只能通过 bootstrap_app_services 组合根注册。"""
    app_config = AppConfig(Mock())

    with patch("bootstrap_app_services.register_market_env_judge") as register_market_env:
        app_config._register_market_env_judge()

    register_market_env.assert_called_once_with(app_config.get_container())
