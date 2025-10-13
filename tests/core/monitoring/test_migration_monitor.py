
import pytest

from zinfra.monitoring.migration_monitor import MonitoringDataType


class TestMonitoringDataType:
    """���Լ����������ö��"""

    def test_monitoring_data_type_values(self):
        """���Լ����������ö��ֵ"""
        assert MonitoringDataType.COUNTER.value == "counter"
        assert MonitoringDataType.GAUGE.value == "gauge"
        assert MonitoringDataType.HISTOGRAM.value == "histogram"
        assert MonitoringDataType.TIMER.value == "timer"

    def test_monitoring_data_type_invalid_access(self):
        """������Ч����"""
        with pytest.raises(AttributeError) as exc:
            _ = MonitoringDataType.INVALID
        assert "INVALID" in str(exc.value)

    def test_monitoring_data_type_completeness(self):
        """����ö��������"""
        expected = ["counter", "gauge", "histogram", "timer"]
        assert [member.value for member in MonitoringDataType] == expected

