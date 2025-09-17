#!/usr/bin/env python3
"""
时间窗口配置审计功能测试

测试时间窗口配置管理器的审计链路功能，包括：
1. 配置变更审计
2. 配置使用审计
3. 数据状态判定审计
"""

import json
from unittest.mock import patch

import pytest

from config.time_window_config import (
    DataTypeCategory,
    TimeWindowConfig,
    TimeWindowConfigManager,
    TimeWindowSpec,
    TimeWindowType,
)


class TestTimeWindowAudit:
    """时间窗口配置审计测试类"""

    @pytest.fixture
    def config_manager(self, tmp_path, monkeypatch):
        """创建测试用的配置管理器"""
        config_file = tmp_path / "test_time_window_config.json"

        # 创建测试配置
        test_config = {
            "default_window": {"days": 30},
            "window_by_type": {"backtest": {"days": 90}},
            "window_by_data_type": {"stock": {"days": 60}},
            "window_by_combination": {},
        }

        config_file.write_text(json.dumps(test_config, indent=2))

        # 设置环境变量指向测试配置文件
        monkeypatch.setenv("TIME_WINDOW_CONFIG_PATH", str(config_file))

        # 重置单例状态
        TimeWindowConfigManager._instance = None
        TimeWindowConfigManager._initialized = False

        manager = TimeWindowConfigManager()
        return manager

    @patch("config.time_window_config.audit_logger")
    def test_audit_config_change_add(self, mock_audit_logger, config_manager):
        """测试配置添加的审计记录"""
        # 准备测试数据
        new_config = TimeWindowConfig(
            default_window=TimeWindowSpec(days=45),
            window_by_type={TimeWindowType.BACKTEST: TimeWindowSpec(days=120)},
            window_by_data_type={},
            window_by_combination={},
        )

        # 执行配置变更审计
        config_manager._audit_config_change(
            action="ADD", config_name="test_config", old_config=None, new_config=new_config
        )

        # 验证审计日志调用
        mock_audit_logger.log.assert_called_once()
        call_args = mock_audit_logger.log.call_args

        assert call_args[1]["stage"] == "time_window_config_change"
        assert call_args[1]["event"] == "config_add"
        assert "new_config_summary" in call_args[1]["data"]
        assert call_args[1]["data"]["action"] == "ADD"
        assert call_args[1]["data"]["config_name"] == "test_config"

    @patch("config.time_window_config.audit_logger")
    def test_audit_config_change_update(self, mock_audit_logger, config_manager):
        """测试配置更新的审计记录"""
        # 准备测试数据
        old_config = TimeWindowConfig(
            default_window=TimeWindowSpec(days=30),
            window_by_type={TimeWindowType.BACKTEST: TimeWindowSpec(days=90)},
            window_by_data_type={},
            window_by_combination={},
        )

        new_config = TimeWindowConfig(
            default_window=TimeWindowSpec(days=45),
            window_by_type={TimeWindowType.BACKTEST: TimeWindowSpec(days=120)},
            window_by_data_type={DataTypeCategory.STOCK: TimeWindowSpec(days=60)},
            window_by_combination={},
        )

        # 执行配置变更审计
        config_manager._audit_config_change(
            action="UPDATE", config_name="test_config", old_config=old_config, new_config=new_config
        )

        # 验证审计日志调用
        mock_audit_logger.log.assert_called_once()
        call_args = mock_audit_logger.log.call_args

        assert call_args[1]["stage"] == "time_window_config_change"
        assert call_args[1]["event"] == "config_update"
        assert "old_config_summary" in call_args[1]["data"]
        assert "new_config_summary" in call_args[1]["data"]
        assert "changes" in call_args[1]["data"]
        assert call_args[1]["data"]["action"] == "UPDATE"

    @patch("config.time_window_config.audit_logger")
    def test_audit_data_state_decision(self, mock_audit_logger, config_manager):
        """测试数据状态判定的审计记录"""
        # 准备测试数据
        decision_factors = {
            "data_quality_score": 0.85,
            "completeness_ratio": 0.92,
            "freshness_hours": 2.5,
            "validation_errors": [],
        }

        # 测试PASS决策
        config_manager.audit_data_state_decision(
            data_state="READY", decision_result="PASS", decision_factors=decision_factors
        )

        # 验证审计日志调用
        mock_audit_logger.log.assert_called_once()
        call_args = mock_audit_logger.log.call_args

        assert call_args[1]["stage"] == "data_state_decision"
        assert call_args[1]["event"] == "decision_pass"
        assert call_args[1]["data"]["data_state"] == "READY"
        assert call_args[1]["data"]["decision_result"] == "PASS"
        assert call_args[1]["data"]["risk_level"] == "LOW"
        assert call_args[1]["data"]["decision_factors"] == decision_factors

    @patch("config.time_window_config.audit_logger")
    def test_audit_data_state_decision_block(self, mock_audit_logger, config_manager):
        """测试BLOCK决策的审计记录"""
        decision_factors = {
            "data_quality_score": 0.45,
            "completeness_ratio": 0.60,
            "freshness_hours": 48.0,
            "validation_errors": ["missing_critical_fields", "data_corruption"],
        }

        # 测试BLOCK决策
        config_manager.audit_data_state_decision(
            data_state="CORRUPTED", decision_result="BLOCK", decision_factors=decision_factors
        )

        # 验证审计日志调用
        call_args = mock_audit_logger.log.call_args

        assert call_args[1]["event"] == "decision_block"
        assert call_args[1]["data"]["risk_level"] == "HIGH"
        assert call_args[1]["data"]["data_state"] == "CORRUPTED"

    @patch("config.time_window_config.audit_logger")
    def test_audit_config_usage(self, mock_audit_logger, config_manager):
        """测试配置使用的审计记录"""
        # 准备测试数据
        config_details = {
            "window_type": "TRAINING",
            "data_type": "STOCK_PRICE",
            "calculated_days": 90,
            "config_source": "window_type_TRAINING",
        }

        performance_metrics = {
            "calculation_time_ms": 15.2,
            "cache_hit": True,
            "memory_usage_mb": 2.1,
        }

        # 执行配置使用审计
        config_manager.audit_config_usage(
            usage_context="date_range_calculation",
            config_details=config_details,
            performance_metrics=performance_metrics,
        )

        # 验证审计日志调用
        mock_audit_logger.log.assert_called_once()
        call_args = mock_audit_logger.log.call_args

        assert call_args[1]["stage"] == "config_usage"
        assert call_args[1]["event"] == "config_accessed"
        assert call_args[1]["data"]["usage_context"] == "date_range_calculation"
        assert call_args[1]["data"]["config_details"] == config_details
        assert call_args[1]["data"]["performance_metrics"] == performance_metrics

    def test_summarize_config(self, config_manager):
        """测试配置摘要生成"""
        config = TimeWindowConfig(
            default_window=TimeWindowSpec(days=30),
            window_by_type={TimeWindowType.BACKTEST: TimeWindowSpec(days=90)},
            window_by_data_type={DataTypeCategory.STOCK: TimeWindowSpec(days=60)},
            window_by_combination={"backtest_stock": TimeWindowSpec(days=120)},
        )

        summary = config_manager._summarize_config(config)

        assert summary["default_window_days"] == 30
        assert summary["window_types_count"] == 1
        assert summary["data_types_count"] == 1
        assert summary["combinations_count"] == 1

    def test_detect_config_changes(self, config_manager):
        """测试配置变更检测"""
        old_config = TimeWindowConfig(
            default_window=TimeWindowSpec(days=30),
            window_by_type={TimeWindowType.BACKTEST: TimeWindowSpec(days=90)},
            window_by_data_type={},
            window_by_combination={},
        )

        new_config = TimeWindowConfig(
            default_window=TimeWindowSpec(days=45),
            window_by_type={
                TimeWindowType.BACKTEST: TimeWindowSpec(days=90),
                TimeWindowType.STRATEGY: TimeWindowSpec(days=180),
            },
            window_by_data_type={DataTypeCategory.STOCK: TimeWindowSpec(days=60)},
            window_by_combination={},
        )

        changes = config_manager._detect_config_changes(old_config, new_config)

        assert len(changes) >= 2
        assert any("default_window_days: 30 -> 45" in change for change in changes)
        assert any("added_window_types" in change for change in changes)

    @patch("config.time_window_config.audit_logger")
    def test_audit_disabled(self, mock_audit_logger, config_manager):
        """测试审计功能禁用时的行为"""
        # 禁用审计
        config_manager._global_settings["audit_enabled"] = False

        # 尝试记录审计日志
        config_manager.audit_data_state_decision(
            data_state="TEST", decision_result="PASS", decision_factors={}
        )

        # 验证审计日志未被调用
        mock_audit_logger.log.assert_not_called()

    @patch("config.time_window_config.audit_logger")
    def test_audit_with_custom_trace_id(self, mock_audit_logger, config_manager):
        """测试使用自定义trace_id的审计记录"""
        custom_trace_id = "test-trace-12345"

        config_manager.audit_config_usage(
            usage_context="test_context", config_details={"test": "data"}, trace_id=custom_trace_id
        )

        # 验证使用了自定义trace_id
        call_args = mock_audit_logger.log.call_args
        assert call_args[1]["trace_id"] == custom_trace_id

    @patch("config.time_window_config.audit_logger")
    def test_audit_exception_handling(self, mock_audit_logger, config_manager):
        """测试审计异常处理"""
        # 模拟审计日志异常
        mock_audit_logger.log.side_effect = Exception("Audit error")

        # 执行审计操作，应该不会抛出异常
        try:
            config_manager.audit_data_state_decision(
                data_state="TEST", decision_result="PASS", decision_factors={}
            )
        except Exception as e:
            pytest.fail(f"审计异常处理失败: {e}")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
