#!/usr/bin/env python3
"""CLI回归测试

测试重构后的CLI架构：
- run_cli函数的成功/失败返回码
- 参数验证和错误处理
- 会话管理集成
- 异常情况的健壮性
"""

import argparse
from unittest.mock import Mock, patch

import pytest

from quant_cli import run_cli


class TestCLIRegression:
    """CLI回归测试套件"""

    def setup_method(self):
        """测试前设置"""
        self.mock_session = Mock()
        self.mock_session.session_id = "test-session-123"
        self.mock_session.add_log = Mock()

    def create_mock_args(self, mode="backtest", **kwargs):
        """创建模拟的命令行参数"""
        args = argparse.Namespace()
        args.mode = mode
        args.config = kwargs.get("config", "test_config")
        args.start_date = kwargs.get("start_date", "2023-01-01")
        args.end_date = kwargs.get("end_date", "2023-12-31")
        args.require_services = kwargs.get("require_services", False)
        args.strategy_config = kwargs.get("strategy_config", "test_strategy")
        args.hpo_config = kwargs.get("hpo_config", "test_hpo")
        args.account_tag = kwargs.get("account_tag", "test_account")
        return args

    @pytest.mark.regression
    def test_run_cli_success_backtest_mode(self):
        """测试回测模式成功场景返回True"""
        args = self.create_mock_args(mode="backtest")

        with patch("quant_cli.QuantSystem") as mock_system_class:
            mock_system = Mock()
            mock_system.check_services.return_value = True
            mock_system_class.return_value = mock_system

            result = run_cli(args, self.mock_session)

            assert result is True
            mock_system.run_backtest.assert_called_once_with(
                args.config, args.start_date, args.end_date
            )

    @pytest.mark.regression
    def test_run_cli_success_train_mode(self):
        """测试训练模式成功场景返回True"""
        args = self.create_mock_args(mode="train")

        with patch("quant_cli.QuantSystem") as mock_system_class:
            mock_system = Mock()
            mock_system.check_services.return_value = True
            mock_system_class.return_value = mock_system

            result = run_cli(args, self.mock_session)

            assert result is True
            mock_system.run_training.assert_called_once_with(args.config)

    @pytest.mark.regression
    def test_run_cli_success_live_mode(self):
        """测试实盘模式成功场景返回True"""
        args = self.create_mock_args(mode="live")

        with patch("quant_cli.QuantSystem") as mock_system_class:
            mock_system = Mock()
            mock_system.check_services.return_value = True
            mock_system_class.return_value = mock_system

            result = run_cli(args, self.mock_session)

            assert result is True
            mock_system.run_live_trading.assert_called_once()

    @pytest.mark.regression
    def test_run_cli_success_auto_mode(self):
        """测试自动交易模式成功场景返回True"""
        args = self.create_mock_args(mode="auto")

        with patch("quant_cli.QuantSystem") as mock_system_class:
            mock_system = Mock()
            mock_system.check_services.return_value = True
            mock_system_class.return_value = mock_system

            result = run_cli(args, self.mock_session)

            assert result is True
            mock_system.run_auto_trading.assert_called_once()

    @pytest.mark.regression
    def test_run_cli_success_hpo_mode(self):
        """测试HPO模式成功场景返回True"""
        args = self.create_mock_args(mode="hpo")

        with patch("quant_cli.QuantSystem") as mock_system_class:
            mock_system = Mock()
            mock_system.check_services.return_value = True
            mock_system_class.return_value = mock_system

            result = run_cli(args, self.mock_session)

            assert result is True
            mock_system.run_hpo.assert_called_once_with(args.strategy_config, args.hpo_config)

    @pytest.mark.regression
    def test_run_cli_failure_missing_backtest_params(self):
        """测试回测模式缺少必需参数返回False"""
        args = self.create_mock_args(mode="backtest", config=None)

        result = run_cli(args, self.mock_session)

        assert result is False

    @pytest.mark.regression
    def test_run_cli_failure_missing_train_config(self):
        """测试训练模式缺少配置返回False"""
        args = self.create_mock_args(mode="train", config=None)

        result = run_cli(args, self.mock_session)

        assert result is False

    @pytest.mark.regression
    def test_run_cli_failure_missing_hpo_params(self):
        """测试HPO模式缺少必需参数返回False"""
        args = self.create_mock_args(mode="hpo", strategy_config=None)

        result = run_cli(args, self.mock_session)

        assert result is False

    @pytest.mark.regression
    def test_run_cli_failure_service_check_failed(self):
        """测试服务检查失败返回False"""
        args = self.create_mock_args(mode="backtest", require_services=True)

        with patch("quant_cli.QuantSystem") as mock_system_class:
            mock_system = Mock()
            mock_system.check_services.return_value = False
            mock_system_class.return_value = mock_system

            result = run_cli(args, self.mock_session)

            assert result is False

    @pytest.mark.regression
    def test_run_cli_failure_exception_handling(self):
        """测试异常情况返回False"""
        args = self.create_mock_args(mode="backtest")

        with patch("quant_cli.QuantSystem") as mock_system_class:
            mock_system_class.side_effect = Exception("System initialization failed")

            result = run_cli(args, self.mock_session)

            assert result is False

    @pytest.mark.regression
    def test_run_cli_with_session_integration(self):
        """测试会话集成功能"""
        args = self.create_mock_args(mode="live")

        with patch("quant_cli.QuantSystem") as mock_system_class:
            mock_system = Mock()
            mock_system.check_services.return_value = True
            mock_system_class.return_value = mock_system

            result = run_cli(args, self.mock_session)

            assert result is True
            # 验证会话对象被正确传递到执行上下文
            mock_system_class.assert_called_once()
            call_args = mock_system_class.call_args[0][0]  # execution_context
            assert call_args["session"] == self.mock_session

    @pytest.mark.regression
    def test_run_cli_without_session(self):
        """测试无会话对象的情况"""
        args = self.create_mock_args(mode="live")

        with patch("quant_cli.QuantSystem") as mock_system_class:
            mock_system = Mock()
            mock_system.check_services.return_value = True
            mock_system_class.return_value = mock_system

            result = run_cli(args, session=None)

            assert result is True
            # 验证无会话时也能正常工作
            mock_system_class.assert_called_once()
            call_args = mock_system_class.call_args[0][0]  # execution_context
            assert call_args["session"] is None

    @pytest.mark.regression
    def test_run_cli_execution_context_structure(self):
        """测试执行上下文结构正确性"""
        args = self.create_mock_args(mode="backtest", account_tag="test_account")

        with patch("quant_cli.QuantSystem") as mock_system_class:
            mock_system = Mock()
            mock_system.check_services.return_value = True
            mock_system_class.return_value = mock_system

            result = run_cli(args, self.mock_session)

            assert result is True
            # 验证执行上下文包含所有必需字段
            call_args = mock_system_class.call_args[0][0]  # execution_context
            assert "start_time" in call_args
            assert "account_tag" in call_args
            assert "cli_args" in call_args
            assert "session" in call_args
            assert call_args["account_tag"] == "test_account"
            assert call_args["session"] == self.mock_session

    @pytest.mark.regression
    def test_run_cli_unknown_mode_handling(self):
        """测试未知模式的处理（理论上不会发生，但测试健壮性）"""
        args = self.create_mock_args(mode="unknown_mode")

        with patch("quant_cli.QuantSystem") as mock_system_class:
            mock_system = Mock()
            mock_system.check_services.return_value = True
            mock_system_class.return_value = mock_system

            result = run_cli(args, self.mock_session)

            # 由于argparse的choices限制，这种情况不应该发生
            # 但如果发生，应该返回False
            assert result is False


class TestCLIMainIntegration:
    """测试main函数与run_cli的集成"""

    @pytest.mark.regression
    def test_main_function_exit_codes(self):
        """测试main函数根据run_cli返回值正确退出"""
        from quant_cli import main

        # 测试成功场景
        with (
            patch("quant_cli.run_cli", return_value=True),
            patch("sys.exit") as mock_exit,
            patch("quant_cli.create_argument_parser") as mock_parser,
        ):
            mock_args = Mock()
            mock_parser.return_value.parse_args.return_value = mock_args

            main()

            mock_exit.assert_called_once_with(0)

        # 测试失败场景
        with (
            patch("quant_cli.run_cli", return_value=False),
            patch("sys.exit") as mock_exit,
            patch("quant_cli.create_argument_parser") as mock_parser,
        ):
            mock_args = Mock()
            mock_parser.return_value.parse_args.return_value = mock_args

            main()

            mock_exit.assert_called_once_with(1)


class TestAppStartCLIModeIntegration:
    """测试app.start_cli_mode与run_cli的集成"""

    @pytest.mark.regression
    def test_start_cli_mode_success_integration(self):
        """测试start_cli_mode成功集成"""
        from app import start_cli_mode

        mock_args = Mock()
        mock_args.mode = "backtest"

        with (
            patch("core.session_manager.session_manager") as mock_session_manager,
            patch("quant_cli.run_cli", return_value=True) as mock_run_cli,
        ):
            mock_session = Mock()
            mock_session.session_id = "test-session-456"
            mock_session_manager.create_session.return_value = mock_session

            result = start_cli_mode(mock_args)

            assert result == 0
            mock_run_cli.assert_called_once_with(mock_args, mock_session)
            mock_session.complete.assert_called_once_with(success=True)

    @pytest.mark.regression
    def test_start_cli_mode_failure_integration(self):
        """测试start_cli_mode失败集成"""
        from app import start_cli_mode

        mock_args = Mock()
        mock_args.mode = "backtest"

        with (
            patch("core.session_manager.session_manager") as mock_session_manager,
            patch("quant_cli.run_cli", return_value=False) as mock_run_cli,
        ):
            mock_session = Mock()
            mock_session.session_id = "test-session-789"
            mock_session_manager.create_session.return_value = mock_session

            result = start_cli_mode(mock_args)

            assert result == 1
            mock_run_cli.assert_called_once_with(mock_args, mock_session)
            mock_session.complete.assert_called_once_with(success=False)

    @pytest.mark.regression
    def test_start_cli_mode_exception_handling(self):
        """测试start_cli_mode异常处理"""
        from app import start_cli_mode

        mock_args = Mock()
        mock_args.mode = "backtest"

        with (
            patch("core.session_manager.session_manager") as mock_session_manager,
            patch("quant_cli.run_cli", side_effect=Exception("CLI execution failed")),
        ):
            mock_session = Mock()
            mock_session.session_id = "test-session-error"
            mock_session_manager.create_session.return_value = mock_session

            result = start_cli_mode(mock_args)

            assert result == 1
            mock_session.add_log.assert_called()
            mock_session.complete.assert_called_once_with(success=False)
