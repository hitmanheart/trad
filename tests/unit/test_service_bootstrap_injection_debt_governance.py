"""文件路径: tests/unit/test_service_bootstrap_injection_debt_governance.py
文件名: test_service_bootstrap_injection_debt_governance.py
文件职责: 保护 ServiceBootstrap 组合根/占位符注册边界，避免真实实现被 None 占位符覆盖。
"""

from typing import Any, cast
from unittest.mock import Mock, patch

from share.interfaces import IMarketEnvJudge
from zinfra.di.container import Container
from zinfra.di.service_bootstrap import ServiceBootstrap


class _FakeMarketEnvJudge:
    def judge_market_state(self, **_kwargs: Any) -> None:
        return None


def test_market_env_placeholder_does_not_override_existing_real_registration() -> None:
    """如果组合根已注册真实市场环境判断服务，ServiceBootstrap 占位符不得覆盖它。"""
    container = cast(Any, Container)()
    service = _FakeMarketEnvJudge()
    container.register_instance(IMarketEnvJudge, service, allow_override=True)

    ServiceBootstrap(container)._register_market_env_services()

    assert cast(Any, container.resolve(IMarketEnvJudge)) is service


def test_register_all_services_invokes_market_env_composition_root() -> None:
    """完整 ServiceBootstrap 路径也必须调用市场环境组合根，避免与 AppConfig 路径分裂。"""
    container = Mock()
    bootstrap = ServiceBootstrap(container)

    with (
        patch.object(bootstrap, "_register_config_services"),
        patch.object(bootstrap, "_register_cache_services"),
        patch.object(bootstrap, "_register_data_services"),
        patch.object(bootstrap, "_register_business_services"),
        patch.object(bootstrap, "_register_system_services"),
        patch.object(bootstrap, "_register_ui_services"),
        patch.object(bootstrap, "_register_migrated_services"),
        patch.object(bootstrap, "_register_enhanced_training_services"),
        patch.object(bootstrap, "_register_evolution_visualization_services"),
        patch.object(bootstrap, "_register_visualization_services"),
        patch.object(bootstrap, "_register_market_env_services"),
        patch("bootstrap_app_services.register_zservices_adapters") as register_adapters,
        patch("bootstrap_app_services.register_technical_indicators") as register_indicators,
        patch("bootstrap_app_services.register_market_env_judge") as register_market_env,
    ):
        bootstrap.register_all_services()

    register_adapters.assert_called_once_with(container)
    register_indicators.assert_called_once_with(container)
    register_market_env.assert_called_once_with(container)


def test_business_services_no_longer_repeat_data_placeholder_registrations() -> None:
    """数据相关 IData* 占位注册只允许在 _register_data_services 中出现一次。"""
    container = Mock()
    bootstrap = ServiceBootstrap(container)

    bootstrap._register_business_services()

    container.register.assert_not_called()
