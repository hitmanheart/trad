import pytest

from zinfra.web_performance.contracts.i_performance_monitor import MetricType


class TestMonitoringDataType:
    """监控数据类型枚举测试"""

    def test_monitoring_data_type_values(self) -> None:
        """监控数据类型枚举值测试"""
        assert MetricType.COUNTER.value == "counter"
        assert MetricType.GAUGE.value == "gauge"
        assert MetricType.HISTOGRAM.value == "histogram"
        assert MetricType.TIMER.value == "timer"

    def test_monitoring_data_type_invalid_access(self) -> None:
        """测试无效访问"""
        # 测试访问不存在的枚举值会抛出异常
        with pytest.raises(ValueError):
            MetricType("invalid_value")

    def test_monitoring_data_type_completeness(self) -> None:
        """测试枚举完整性"""
        expected = ["counter", "gauge", "histogram", "timer"]
        assert [member.value for member in MetricType] == expected
