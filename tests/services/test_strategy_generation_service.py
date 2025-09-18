"""
策略生成服务单元测试
"""

from unittest.mock import MagicMock, patch

import pytest

from core.interfaces import StrategyType
from services.strategy_generation_service import StrategyGenerationService


class TestStrategyGenerationService:
    """策略生成服务单元测试"""

    def setup_method(self):
        """测试前置设置"""
        self.mock_config_manager = MagicMock()
        self.mock_strategy_manager = MagicMock()

        # 模拟 HyperparameterOptimizer 以避免初始化错误
        with patch("services.strategy_generation_service.HyperparameterOptimizer"):
            # 创建服务实例
            self.service = StrategyGenerationService(
                config_manager=self.mock_config_manager, strategy_manager=self.mock_strategy_manager
            )

    def test_service_initialization_with_di_container(self):
        """测试服务在无显式依赖时能成功从DI容器获取配置"""
        # 模拟 get_service 函数返回配置管理器
        mock_config_manager = MagicMock()

        with patch("core.app_config.get_service") as mock_get_service:
            with patch("services.strategy_generation_service.HyperparameterOptimizer"):
                # 设置模拟返回值
                mock_get_service.return_value = mock_config_manager

                # 创建服务实例（不提供显式依赖）
                service = StrategyGenerationService()

                # 验证从DI容器获取配置管理器
                from core.interfaces import IConfigManager

                mock_get_service.assert_called_once_with(IConfigManager)

                # 验证配置管理器被正确设置
                assert service.config_manager is mock_config_manager
                assert service.config_manager is not None

    def test_service_initialization_with_explicit_config(self):
        """测试服务使用显式提供的配置管理器"""
        explicit_config = MagicMock()

        with patch("services.strategy_generation_service.HyperparameterOptimizer"):
            # 创建服务实例（提供显式配置）
            service = StrategyGenerationService(config_manager=explicit_config)

            # 验证使用显式提供的配置管理器
            assert service.config_manager is explicit_config

    def test_setup_ai_framework_with_none_config_manager(self):
        """测试配置管理器为None时_setup_ai_framework的错误处理"""
        with patch("services.strategy_generation_service.HyperparameterOptimizer"):
            # 创建服务实例并将配置管理器设为None
            service = StrategyGenerationService(config_manager=MagicMock())
            service.config_manager = None

            # 验证抛出有意义的错误
            with pytest.raises(ValueError, match="配置管理器未初始化"):
                service._setup_ai_framework()

    def test_run_generation_cycle_returns_report(self):
        """测试 run_generation_cycle 返回非 None 报告"""
        # 模拟 AI 框架返回报告
        mock_report = {
            "best_strategy": {"id": "test_strategy", "fitness": 0.85},
            "performance": {"return": 0.15, "sharpe": 1.2},
            "generation_count": 5,
        }

        # 设置模拟的 AI 框架
        mock_ai_framework = MagicMock()
        mock_ai_framework.run_evolutionary_cycle.return_value = mock_report
        self.service.ai_framework = mock_ai_framework

        # 模拟 _process_best_strategy 方法
        self.service._process_best_strategy = MagicMock()

        # 执行测试
        result = self.service.run_generation_cycle(
            strategy_config_name="test_strategy", evo_generations=5, hpo_trials_per_individual=10
        )

        # 断言返回值
        assert result is not None, "run_generation_cycle should return a non-None report"
        assert result == mock_report, "Should return the exact report from AI framework"
        assert "best_strategy" in result, "Report should contain best_strategy"
        assert "performance" in result, "Report should contain performance metrics"

        # 验证 AI 框架被正确调用
        mock_ai_framework.run_evolutionary_cycle.assert_called_once_with(
            strategy_config_name="test_strategy",
            hpo_config_name="default",
            evo_generations=5,
            hpo_trials_per_individual=10,
        )

    def test_run_generation_cycle_ai_framework_none(self):
        """测试 AI 框架为 None 时的行为"""
        # 设置 AI 框架为 None
        self.service.ai_framework = None

        # 执行测试
        result = self.service.run_generation_cycle()

        # 断言返回 None（当前实现）
        assert result is None, "Should return None when AI framework is not available"

    def test_generate_strategy_interface_captures_report(self):
        """测试 generate_strategy_interface 捕获并转发报告"""
        # 模拟报告
        mock_report = {
            "best_strategy": {"id": "test_strategy", "fitness": 0.85},
            "performance": {"return": 0.15, "sharpe": 1.2},
        }

        # 模拟 run_generation_cycle 返回报告
        with patch.object(self.service, "run_generation_cycle", return_value=mock_report):
            result = self.service.generate_strategy_interface(
                strategy_type=StrategyType.MOMENTUM,
                parameters={"strategy_config_name": "test", "evo_generations": 3},
            )

        # 断言结果包含报告
        assert result["success"] is True
        assert "report" in result
        assert result["report"] == mock_report
        assert result["strategy_type"] == "momentum"

    def test_run_method_captures_report(self):
        """测试 run 方法捕获并记录报告"""
        # 模拟报告
        mock_report = {
            "best_strategy": {"id": "test_strategy", "fitness": 0.85},
            "performance": {"return": 0.15, "sharpe": 1.2},
        }

        # 模拟 run_generation_cycle 返回报告
        with patch.object(self.service, "run_generation_cycle", return_value=mock_report):
            with patch("services.strategy_generation_service.logger") as mock_logger:
                self.service.run()

                # 验证日志记录了报告
                mock_logger.info.assert_any_call(f"策略生成服务运行完成，报告: {mock_report}")

    def test_run_generation_cycle_exception_handling(self):
        """测试异常处理"""
        # 设置 AI 框架抛出异常
        mock_ai_framework = MagicMock()
        mock_ai_framework.run_evolutionary_cycle.side_effect = Exception("Test error")
        self.service.ai_framework = mock_ai_framework

        # 执行测试并验证异常被重新抛出
        with pytest.raises(Exception, match="Test error"):
            self.service.run_generation_cycle()
