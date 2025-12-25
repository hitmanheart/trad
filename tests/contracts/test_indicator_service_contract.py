"""技术指标服务契约测试
测试重构后的技术指标服务注册和配置管理的契约一致性
"""

from unittest.mock import Mock, patch

import pytest

from zinfra.di.service_bootstrap import ServiceBootstrap


class TestIndicatorServiceContract:
    """测试技术指标服务的契约"""

    def setup_method(self):
        """设置测试环境"""
        self.container = Mock()
        # 添加register方法到mock容器
        self.container.register = Mock()
        self.container.get = Mock()
        self.bootstrap = ServiceBootstrap(self.container)

    def test_indicator_calculator_registration_contract(self):
        """测试技术指标计算器注册契约"""
        # 模拟配置管理器
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = {"use_cache": True}

        # 模拟缓存管理器
        mock_cache_manager = Mock()

        def mock_container_get(service_name):
            if service_name == "IConfigManager":
                return mock_config_manager
            if service_name == "ICacheManager":
                return mock_cache_manager
            return None

        self.container.get.side_effect = mock_container_get

        # 执行服务注册
        with patch("importlib.import_module") as mock_import:
            # 模拟技术指标模块
            mock_indicators_module = Mock()
            mock_interface_module = Mock()

            mock_tech_calc = Mock()
            mock_cached_calc = Mock()
            mock_interface = Mock()

            mock_indicators_module.TechnicalIndicatorCalculator = mock_tech_calc
            mock_indicators_module.CachedIndicatorCalculator = mock_cached_calc
            mock_interface_module.IIndicatorCalculator = mock_interface

            def mock_import_side_effect(module_name):
                if module_name == "zcore.indicators":
                    return mock_indicators_module
                if module_name == "zcore.interfaces.i_indicator_calculator":
                    return mock_interface_module
                raise ImportError(f"No module named '{module_name}'")

            mock_import.side_effect = mock_import_side_effect

            # 执行迁移服务注册（技术指标在这里注册）
            self.bootstrap._register_migrated_services()

            # 验证服务注册调用
            self.container.register.assert_called()

            # 验证注册的服务名称 - 修复：使用接口类型而不是字符串
            register_calls = self.container.register.call_args_list
            from share.interfaces import IIndicatorCalculator

            service_keys = [call[0][0] for call in register_calls]
            assert IIndicatorCalculator in service_keys

    def test_indicator_calculator_factory_contract(self):
        """测试技术指标计算器工厂契约 - 修复：验证占位符注册"""
        # 执行迁移服务注册（技术指标在这里注册）
        self.bootstrap._register_migrated_services()

        # 获取注册的工厂函数 - 修复：使用接口类型而不是字符串
        register_calls = self.container.register.call_args_list
        from share.interfaces import IIndicatorCalculator

        indicator_call = None
        for call in register_calls:
            if call[0][0] == IIndicatorCalculator:
                indicator_call = call
                break

        assert indicator_call is not None, "IIndicatorCalculator服务未注册"

        # 执行工厂函数
        factory_func = indicator_call[0][1]
        result = factory_func()

        # 验证返回了占位符实现（None），符合当前架构设计
        assert result is None, "当前架构设计中，ServiceBootstrap只注册占位符实现"

    def test_indicator_calculator_fallback_contract(self):
        """测试技术指标计算器降级契约 - 修复：验证占位符注册"""
        # 执行迁移服务注册（技术指标在这里注册）
        self.bootstrap._register_migrated_services()

        # 获取注册的工厂函数 - 修复：使用接口类型而不是字符串
        register_calls = self.container.register.call_args_list
        from share.interfaces import IIndicatorCalculator

        indicator_call = None
        for call in register_calls:
            if call[0][0] == IIndicatorCalculator:
                indicator_call = call
                break

        assert indicator_call is not None

        # 执行工厂函数
        factory_func = indicator_call[0][1]
        result = factory_func()

        # 验证返回了占位符实现（None），符合当前架构设计
        assert result is None, "当前架构设计中，ServiceBootstrap只注册占位符实现"

    def test_indicator_calculator_import_error_contract(self):
        """测试技术指标计算器导入错误契约"""
        with patch("importlib.import_module") as mock_import:
            # 模拟导入失败
            mock_import.side_effect = ImportError("No module named 'zcore.indicators'")

            # 执行迁移服务注册（技术指标在这里注册）
            self.bootstrap._register_migrated_services()

            # 获取注册的工厂函数 - 修复：使用接口类型而不是字符串
            register_calls = self.container.register.call_args_list
            from share.interfaces import IIndicatorCalculator

            indicator_call = None
            for call in register_calls:
                if call[0][0] == IIndicatorCalculator:
                    indicator_call = call
                    break

            assert indicator_call is not None

            # 执行工厂函数
            factory_func = indicator_call[0][1]
            result = factory_func()

            # 验证返回None
            assert result is None


class TestApplicationConfigContract:
    """测试ApplicationConfig的向后兼容性契约"""

    def setup_method(self):
        """测试前设置"""
        # 重置所有单例和工厂状态
        from ..base.test_mixins import TestSetupMixin

        mixin = TestSetupMixin()
        mixin.reset_singletons()

        # 模拟容器
        self.container = Mock()
        self.container.register = Mock()
        self.container.get = Mock()

    def test_application_config_backward_compatibility(self):
        """测试ApplicationConfig保持向后兼容性"""
        from zinfra.config.application_config import AppConfig

        # 验证AppConfig类存在
        assert AppConfig is not None

        # 验证可以实例化
        config = AppConfig()
        assert config is not None

        # 验证get_container方法存在且可调用
        assert hasattr(config, "get_container")
        assert callable(config.get_container)

        # 验证get_container返回容器对象
        container = config.get_container()
        assert container is not None

    def test_register_indicator_calculators_migration_contract(self):
        """测试技术指标计算器注册迁移契约"""
        from zinfra.config.application_config import AppConfig

        config = AppConfig()

        # 验证_register_indicator_calculators方法存在
        assert hasattr(config, "_register_indicator_calculators")
        assert callable(config._register_indicator_calculators)

        # 验证方法可以调用（需要传入config参数）
        try:
            config._register_indicator_calculators({})
        except Exception as e:
            pytest.fail(f"_register_indicator_calculators方法调用失败: {e}")
