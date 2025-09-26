
import pytest

from core.monitoring.migration_monitor import MonitoringDataType


class TestMonitoringDataType:
    """测试监控数据类型枚举"""

    def test_monitoring_data_type_values(self):
        """测试监控数据类型枚举值"""
        assert MonitoringDataType.COUNTER.value == "counter"
        assert MonitoringDataType.GAUGE.value == "gauge"
        assert MonitoringDataType.HISTOGRAM.value == "histogram"
        assert MonitoringDataType.TIMER.value == "timer"

    def test_monitoring_data_type_invalid_access(self):
        """测试无效访问"""
        with pytest.raises(AttributeError) as exc:
            _ = MonitoringDataType.INVALID
        assert "MonitoringDataType" in str(exc.value)

    def test_monitoring_data_type_completeness(self):
        """测试枚举完整性"""
        expected = ["counter", "gauge", "histogram", "timer"]
        assert [member.value for member in MonitoringDataType] == expected

