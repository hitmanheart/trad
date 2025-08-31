import logging

from typing import TYPE_CHECKING, Any, Dict

if TYPE_CHECKING:
    from trad_data.quality_report import DataQualityReport


class AlertingManager:
    """
    负责根据数据质量报告和配置的阈值，检查并触发告警。
    """

    def __init__(self, alert_config: Dict[str, Any]):
        """
        初始化告警管理器。

        Args:
            alert_config (Dict[str, Any]): 告警相关的配置，
                                             例如：{'enabled': True, 'threshold': {'missing_ratio': 0.1, 'outlier_ratio': 0.05}}
        """
        self.config = alert_config
        self.logger = logging.getLogger(self.__class__.__name__)

    def check_alerts(self, quality_report: "DataQualityReport"):
        """
        根据数据质量报告检查是否需要触发告警。

        Args:
            quality_report (DataQualityReport): 数据质量报告对象。
        """
        if not self.config.get("enabled", False):
            return

        self.logger.info("开始检查数据质量告警...")

        thresholds = self.config.get("thresholds", {})  # Use 'thresholds' to be consistent
        report_summary = quality_report.get_summary()

        for metric, threshold_value in thresholds.items():
            actual_value = report_summary.get(metric)

            if actual_value is not None and threshold_value is not None and actual_value > threshold_value:
                self.logger.warning(
                    f"数据质量告警: {metric}过高! 阈值: {threshold_value:.2%}, 实际: {actual_value:.2%}"
                )

        self.logger.info("数据质量告警检查完成。")
