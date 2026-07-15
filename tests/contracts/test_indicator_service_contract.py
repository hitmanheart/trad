"""技术指标服务契约测试
测试重构后的技术指标服务注册和配置管理的契约一致性
"""

from __future__ import annotations

from bootstrap_app_services import register_indicator_calculator
from share.interfaces import IIndicatorCalculator
from zinfra.di.container import Container
from zinfra.di.service_bootstrap import ServiceBootstrap


class TestIndicatorServiceContract:
    """测试技术指标服务的契约"""

    def setup_method(self) -> None:
        """设置测试环境"""
        self.container = Container()
        self.bootstrap = ServiceBootstrap(self.container)

    def test_indicator_calculator_registration_contract(self) -> None:
        """技术指标只能由组合根注册 typed 接口与兼容别名。"""
        register_indicator_calculator(self.container, {"cache_enabled": False})

        assert self.container.is_registered(IIndicatorCalculator)
        assert self.container.is_registered("IIndicatorCalculator")

    def test_indicator_calculator_factory_contract(self) -> None:
        """typed factory 必须产生真实计算器，不得使用 None 占位符。"""
        register_indicator_calculator(self.container, {"cache_enabled": False})

        assert self.container.resolve(IIndicatorCalculator) is not None

    def test_indicator_calculator_fallback_contract(self) -> None:
        """字符串兼容别名必须委托同一 typed singleton。"""
        register_indicator_calculator(self.container, {"cache_enabled": False})

        assert self.container.resolve("IIndicatorCalculator") is self.container.resolve(
            IIndicatorCalculator
        )

    def test_indicator_calculator_import_error_contract(self) -> None:
        """zinfra bootstrap 不得重新注册跨层指标占位符。"""
        self.bootstrap.register_migrated_services()

        assert not self.container.is_registered(IIndicatorCalculator)
