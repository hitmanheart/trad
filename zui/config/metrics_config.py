#!/usr/bin/env python3
"""
Metrics configuration for UI components

Centralized configuration for all metrics displayed across different pages
"""

from dataclasses import dataclass
from typing import Any, overload


@dataclass
class MetricConfig:
    """Configuration for a single metric"""

    label: str
    help: str = ""
    help_text: str | None = None
    delta_color: str | None = None
    format_type: str = "default"  # default, percentage, bytes, count
    unit: str | None = None

    def __post_init__(self) -> None:
        # Backward/forward compatibility:
        # - legacy tests use `help_text`
        # - existing code uses `help`
        if self.help_text is None:
            self.help_text = self.help
        else:
            self.help = self.help_text


class MetricsConfigManager:
    """Manager for metrics configurations across all pages"""

    # System Overview Page Metrics
    SYSTEM_STATUS_METRICS = [
        MetricConfig(
            label="系统状态",
            help="当前系统整体运行状态，包括核心服务和模块健康度",
            delta_color="normal",
        ),
        MetricConfig(
            label="运行时间", help="系统连续运行时间，反映系统稳定性", format_type="duration"
        ),
        MetricConfig(
            label="活跃模块",
            help="当前正在运行的功能模块数量与总模块数的比例",
            format_type="fraction",
        ),
        MetricConfig(
            label="连接数", help="当前活跃的网络连接数量，反映系统负载情况", format_type="count"
        ),
    ]

    RESOURCE_MONITORING_METRICS = [
        MetricConfig(
            label="CPU使用率",
            help="当前CPU使用率，反映系统计算负载趋势",
            format_type="percentage",
            unit="%",
        ),
        MetricConfig(
            label="内存使用率",
            help="当前内存使用率，监控内存资源消耗情况",
            format_type="percentage",
            unit="%",
        ),
        MetricConfig(
            label="磁盘使用率",
            help="当前磁盘空间使用率，预防存储空间不足",
            format_type="percentage",
            unit="%",
        ),
        MetricConfig(
            label="网络流量",
            help="当前网络流量使用情况，监控网络带宽消耗",
            format_type="bytes",
            unit="MB/s",
        ),
    ]

    # Background Service Page Metrics
    SERVICE_OVERVIEW_METRICS = [
        MetricConfig(
            label="运行中服务",
            help="当前正在运行的后台服务数量",
            format_type="count",
            delta_color="normal",
        ),
        MetricConfig(
            label="停止服务",
            help="当前已停止的后台服务数量",
            format_type="count",
            delta_color="off",
        ),
        MetricConfig(
            label="异常服务",
            help="当前出现异常的后台服务数量，需要关注",
            format_type="count",
            delta_color="inverse",
        ),
        MetricConfig(label="总服务数", help="系统中配置的后台服务总数量", format_type="count"),
    ]

    # Evolution Monitoring Page Metrics
    EVOLUTION_OVERVIEW_METRICS = [
        MetricConfig(
            label="当前代数", help="进化算法当前运行的代数，反映算法进展", format_type="count"
        ),
        MetricConfig(
            label="最佳适应度",
            help="当前代数中的最佳适应度值，反映优化效果",
            format_type="percentage",
        ),
        MetricConfig(
            label="活跃部落", help="当前参与进化的部落数量，反映算法多样性", format_type="count"
        ),
        MetricConfig(
            label="收敛状态", help="算法收敛状态，判断是否需要调整参数", format_type="status"
        ),
    ]

    @classmethod
    @overload
    def get_metrics_config(
        cls, page_type: str, section: None = None
    ) -> dict[str, list["MetricConfig"]]:
        ...

    @classmethod
    @overload
    def get_metrics_config(cls, page_type: str, section: str) -> list["MetricConfig"]:
        ...

    @classmethod
    def get_metrics_config(
        cls, page_type: str, section: str | None = None
    ) -> dict[str, list["MetricConfig"]] | list["MetricConfig"]:
        """
        Get metrics configuration for specific page and section

        Args:
            page_type: Page type (system_overview, background_service, evolution_monitoring)
            section: Section within the page (status, resource, overview, etc.)

        Returns:
            If `section` is provided: List of MetricConfig objects.
            If `section` is None: Dict of section -> list[MetricConfig].
        """
        config_map = {
            "system_overview": {
                "status": cls.SYSTEM_STATUS_METRICS,
                "resource": cls.RESOURCE_MONITORING_METRICS,
            },
            "background_service": {"overview": cls.SERVICE_OVERVIEW_METRICS},
            "evolution_monitoring": {
                "overview": cls.EVOLUTION_OVERVIEW_METRICS,
                "mock_overview": cls.EVOLUTION_OVERVIEW_METRICS,
            },
        }

        page_config = config_map.get(page_type, {})
        if section is None:
            return page_config
        return page_config.get(section, [])

    @classmethod
    def get_metric_labels(cls, page_type: str, section: str) -> list[str]:
        """Get list of metric labels for specific page and section"""
        configs = cls.get_metrics_config(page_type, section)
        return [config.label for config in configs]

    @classmethod
    def get_metric_help_text(cls, page_type: str, section: str, label: str) -> str:
        """Get help text for specific metric"""
        configs = cls.get_metrics_config(page_type, section)
        if isinstance(configs, list):
            for config in configs:
                if config.label == label:
                    return config.help_text or ""
        return ""

    @classmethod
    def format_metric_value(cls, value: Any, format_type: str, unit: str | None = None) -> str:
        """
        Format metric value according to its type

        Args:
            value: Raw metric value
            format_type: Format type (default, percentage, bytes, count, duration, fraction, status)
            unit: Optional unit suffix

        Returns:
            Formatted string value
        """
        if value is None:
            return "N/A"

        if format_type == "percentage":
            if isinstance(value, (int, float)):
                return f"{value:.1f}%"
            return str(value)

        elif format_type == "bytes":
            if isinstance(value, (int, float)):
                if value >= 1024:
                    return f"{value / 1024:.1f}GB"
                return f"{value:.1f}MB"
            return str(value)

        elif format_type == "count":
            return str(int(value)) if isinstance(value, (int, float)) else str(value)

        elif format_type == "duration":
            return str(value)  # Duration should be pre-formatted

        elif format_type == "fraction":
            return str(value)  # Fraction should be pre-formatted like "8/10"

        elif format_type == "status":
            return str(value)

        else:  # default
            formatted = str(value)
            if unit:
                formatted += f" {unit}"
            return formatted


# Convenience functions for backward compatibility
def get_system_overview_resource_config() -> list[MetricConfig]:
    """Get resource monitoring metrics configuration"""
    return MetricsConfigManager.get_metrics_config("system_overview", "resource")


def get_service_overview_config() -> list[MetricConfig]:
    """Get service overview metrics configuration"""
    return MetricsConfigManager.get_metrics_config("background_service", "overview")


def get_evolution_overview_config() -> list[MetricConfig]:
    """Get evolution overview metrics configuration"""
    return MetricsConfigManager.get_metrics_config("evolution_monitoring", "overview")
