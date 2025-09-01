"""
测试QuantSystem初始化组件的单元测试
验证拆分后的私有方法独立性和可测试性
"""

from unittest.mock import MagicMock, patch

from quant_cli import QuantSystem


class TestQuantSystemInitialization:
    """测试QuantSystem初始化逻辑拆分后的各组件"""

    def test_init_config_loader(self):
        """测试配置加载器初始化"""
        with patch("backtest.configs.backtest_config_loader.BacktestConfigLoader") as mock_config_loader, patch(
            "config.config_manager.ConfigManager"
        ) as mock_config_manager:
            # 创建模拟实例
            mock_loader_instance = MagicMock()
            mock_config_loader.return_value = mock_loader_instance
            mock_config_manager_instance = MagicMock()
            mock_config_manager.return_value = mock_config_manager_instance

            # 创建QuantSystem实例（不调用完整初始化）
            qs = QuantSystem.__new__(QuantSystem)
            qs.config = {}

            # 测试配置加载器初始化
            qs._init_config_loader()

            assert qs.config_loader is not None
            assert qs.config_manager is not None
            mock_loader_instance.load_config.assert_called_once()

    def test_init_data_layer(self):
        """测试数据层组件初始化"""
        with patch("trad_data.data_cache.DataCache") as mock_data_cache, patch(
            "trad_data.loader.data_loader.DataLoader"
        ) as mock_data_loader, patch("backtest.data_handling.data_manager.BacktestDataManager") as mock_data_manager:
            # 设置模拟返回值
            mock_cache_instance = MagicMock()
            mock_data_cache.get_instance.return_value = mock_cache_instance
            mock_loader_instance = MagicMock()
            mock_data_loader.return_value = mock_loader_instance
            mock_manager_instance = MagicMock()
            mock_data_manager.return_value = mock_manager_instance

            # 创建QuantSystem实例
            qs = QuantSystem.__new__(QuantSystem)
            qs.config = {}

            # 测试数据层初始化
            qs._init_data_layer()

            assert qs.data_cache is not None
            assert qs.data_manager is not None
            mock_data_cache.get_instance.assert_called_once()
            mock_data_manager.assert_called_once_with(data_loader=mock_loader_instance)

    def test_init_strategy_manager_success(self):
        """测试策略管理器初始化成功场景"""
        with patch("core.utils.strategy_config_manager.StrategyConfigManager") as mock_config_manager, patch(
            "strategies.strategy_manager.StrategyManager"
        ) as _mock_strategy_manager:
            # 设置模拟返回值
            mock_config_instance = MagicMock()
            mock_config_manager.return_value = mock_config_instance
            mock_config_instance.load_strategy_config.return_value = {"strategies": {}}
            mock_manager_instance = MagicMock()
            _mock_strategy_manager.return_value = mock_manager_instance

            # 创建QuantSystem实例
            qs = QuantSystem.__new__(QuantSystem)
            qs.config = {}

            # 测试策略管理器初始化
            qs._init_strategy_manager()

            assert qs.strategy_manager is not None
            assert qs.strategy_manager == mock_manager_instance

    def test_init_strategy_manager_failure(self):
        """测试策略管理器初始化失败场景"""
        with patch("core.utils.strategy_config_manager.StrategyConfigManager") as mock_config_manager, patch(
            "strategies.strategy_manager.StrategyManager"
        ) as _mock_strategy_manager:
            # 设置异常场景
            mock_config_manager.side_effect = Exception("配置加载失败")

            # 创建QuantSystem实例
            qs = QuantSystem.__new__(QuantSystem)
            qs.config = {}

            # 测试策略管理器初始化失败处理
            qs._init_strategy_manager()

            assert qs.strategy_manager is None

    def test_init_backtest_engine(self):
        """测试回测引擎初始化"""
        with patch("backtest.engine.backtest_engine.BacktestEngine") as mock_backtest_engine, patch(
            "backtest.results.result_analyzer.BacktestResultAnalyzer"
        ) as mock_analyzer, patch("strategies.sector_rotation_analyzer.SectorRotationAnalyzer") as mock_sector_analyzer:
            # 设置模拟返回值
            mock_engine_instance = MagicMock()
            mock_backtest_engine.return_value = mock_engine_instance
            mock_analyzer_instance = MagicMock()
            mock_analyzer.return_value = mock_analyzer_instance
            mock_sector_instance = MagicMock()
            mock_sector_analyzer.return_value = mock_sector_instance

            # 创建QuantSystem实例
            qs = QuantSystem.__new__(QuantSystem)
            qs.config_manager = MagicMock()
            qs.data_manager = MagicMock()

            # 测试回测引擎初始化
            qs._init_backtest_engine()

            assert qs.backtest_engine is not None
            assert qs.result_analyzer is not None
            assert qs.sector_rotation_analyzer is not None

    def test_init_system_services(self):
        """测试系统服务初始化"""
        with patch("core.system_status.SystemStatus") as mock_system_status, patch(
            "core.system_status.TaskManager"
        ) as mock_task_manager, patch("strategies.risk.risk_manager.RiskManager") as mock_risk_manager, patch(
            "strategies.market_env_judge.MarketEnvJudge"
        ) as mock_market_judge, patch(
            "core.evaluation.dynamic_parameter_adjuster.DynamicParameterAdjuster"
        ) as mock_adjuster:
            # 设置模拟返回值
            mock_system_instance = MagicMock()
            mock_system_status.return_value = mock_system_instance
            mock_task_instance = MagicMock()
            mock_task_manager.return_value = mock_task_instance
            mock_risk_instance = MagicMock()
            mock_risk_manager.return_value = mock_risk_instance
            mock_market_instance = MagicMock()
            mock_market_judge.return_value = mock_market_instance
            mock_adjuster_instance = MagicMock()
            mock_adjuster.return_value = mock_adjuster_instance

            # 创建QuantSystem实例
            qs = QuantSystem.__new__(QuantSystem)
            qs.config = {"strategy": {}}
            qs.strategy_evaluator = MagicMock()
            qs.market_judge = mock_market_instance
            qs.risk_manager = mock_risk_instance

            # 测试系统服务初始化
            qs._init_system_services()

            assert qs.system_status is not None
            assert qs.task_manager is not None
            assert qs.risk_manager is not None
            assert qs.market_judge is not None
            assert qs.dynamic_parameter_adjuster is not None

    def test_full_initialization_integration(self):
        """测试完整初始化流程集成"""
        with patch.object(QuantSystem, "_init_config_loader"), patch.object(
            QuantSystem, "_init_data_layer"
        ), patch.object(QuantSystem, "_init_strategy_manager"), patch.object(
            QuantSystem, "_init_backtest_engine"
        ), patch.object(QuantSystem, "_init_analysis_tools"), patch.object(
            QuantSystem, "_init_training_system"
        ), patch.object(QuantSystem, "_init_system_services"), patch.object(
            QuantSystem, "_init_ai_framework"
        ), patch.object(QuantSystem, "_init_arbitrator"):
            # 创建QuantSystem实例
            qs = QuantSystem()

            # 验证所有私有方法都被调用
            qs._init_config_loader.assert_called_once()
            qs._init_data_layer.assert_called_once()
            qs._init_strategy_manager.assert_called_once()
            qs._init_backtest_engine.assert_called_once()
            qs._init_analysis_tools.assert_called_once()
            qs._init_training_system.assert_called_once()
            qs._init_system_services.assert_called_once()
            qs._init_ai_framework.assert_called_once()
            qs._init_arbitrator.assert_called_once()
