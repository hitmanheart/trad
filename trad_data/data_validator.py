"""This module defines the DataValidator class, which serves as a unified entry point for
data quality checks, orchestrating various validation and cleaning tools.
"""

import logging
from collections.abc import Mapping

import pandas as pd

from .missing_value_handler import MissingValueHandler
from .outlier_detector import OutlierDetector
from .quality_report import DataQualityReport

logger = logging.getLogger(__name__)

JsonDict = dict[str, object]


def _json_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _float_or_default(value: object, default: float = 0.0) -> float:
    if isinstance(value, int | float | str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


class DataValidator:
    """A unified data validator that acts as a single entry point for data quality checks.
    It orchestrates MissingValueHandler, OutlierDetector, and DataQualityReport
    to provide a complete and configurable data validation workflow.
    """

    def __init__(self, data_type: str, config: Mapping[str, object]):
        """Initializes the DataValidator.

        Args:
            data_type (str): The type of data being processed (e.g., 'daily', 'fund_flow').
            config: The data quality configuration, typically from
            the 'data_quality' section of config.json.

        """
        self.data_type = data_type
        self.config: JsonDict = dict(config)
        self.is_enabled = bool(self.config.get("enabled", False))
        self.report = DataQualityReport(data_type, _json_dict(self.config.get("report_config", {})))
        self.missing_value_handler: MissingValueHandler | None = None
        self.outlier_detector: OutlierDetector | None = None

        if not self.is_enabled:
            return

        mv_config = self.config.get("missing_values")
        if isinstance(mv_config, Mapping) and bool(mv_config.get("enabled", False)):
            self.missing_value_handler = MissingValueHandler(_json_dict(mv_config))

        od_config = self.config.get("outliers")
        if isinstance(od_config, Mapping) and bool(od_config.get("enabled", False)):
            self.outlier_detector = OutlierDetector(_json_dict(od_config))

    def validate(self, df: pd.DataFrame, symbol: str) -> tuple[pd.DataFrame, DataQualityReport]:
        """Executes the full data validation workflow on the given DataFrame.

        Args:
            df (pd.DataFrame): The input DataFrame to be validated.
            symbol (str): The symbol being processed, used for logging.

        Returns:
            A tuple containing:
            - pd.DataFrame: The cleaned and validated DataFrame.
            - DataQualityReport: The quality report containing details of the validation.

        """
        if not self.is_enabled:
            logger.debug(
                "[DataValidator] Validation skipped for '%s' as it is disabled.",
                self.data_type,
            )
            return df, self.report

        if df.empty:
            logger.warning(
                "[DataValidator] Input DataFrame for '%s' is empty. Skipping validation.",
                self.data_type,
            )
            self.report.record_initial_state(df)
            self.report.record_final_state(df)
            return df, self.report

        logger.info("Starting data validation for '%s'...", self.data_type)
        self.report.record_initial_state(df)

        df_clean = df.copy()

        # Step 1: Handle missing values
        if self.missing_value_handler:
            try:
                df_clean, missing_info = self.missing_value_handler.handle(df_clean)
                if missing_info:
                    self.report.record_missing_values(missing_info)
                    logger.warning(
                        "[DataValidator] Missing values found and handled for '%s'.",
                        self.data_type,
                    )
            except (TypeError, ValueError, KeyError, AttributeError) as e:
                logger.error(
                    "[DataValidator] Error during missing value handling for '%s': %s",
                    self.data_type,
                    e,
                    exc_info=True,
                )

        # Step 2: Detect and handle outliers
        if self.outlier_detector:
            try:
                df_clean, outlier_info = self.outlier_detector.handle(df_clean)
                if outlier_info:
                    self.report.record_outliers(outlier_info)
                    logger.warning(
                        "[DataValidator] Outliers found and handled for '%s'.",
                        self.data_type,
                    )
            except (TypeError, ValueError, KeyError, AttributeError) as e:
                logger.error(
                    "[DataValidator] Error during outlier detection for '%s': %s",
                    self.data_type,
                    e,
                    exc_info=True,
                )

        # Record the final state and save the report
        self.report.record_final_state(df_clean)
        self.report.save()
        self._check_and_warn(self.report, symbol)

        logger.info("Data validation for '%s' completed.", self.data_type)

        return df_clean, self.report

    def _check_and_warn(self, report: DataQualityReport, symbol: str):
        """Checks the quality report for any issues that exceed thresholds and logs warnings."""
        summary = report.get_summary()
        thresholds = _json_dict(self.config.get("alert_thresholds", {}))

        missing_ratio_threshold = _float_or_default(thresholds.get("missing_value_ratio", 0.05), 0.05)
        total_missing_ratio = _float_or_default(summary.get("total_missing_ratio", 0.0))
        if total_missing_ratio > missing_ratio_threshold:
            logger.warning(
                "DATA_QUALITY_ALERT for %s: Missing value ratio (%.2f%%) exceeds threshold (%.2f%%)",
                symbol,
                total_missing_ratio * 100.0,
                float(missing_ratio_threshold) * 100.0,
            )

        outlier_ratio_threshold = _float_or_default(thresholds.get("outlier_ratio", 0.01), 0.01)
        total_outlier_ratio = _float_or_default(summary.get("total_outlier_ratio", 0.0))
        if total_outlier_ratio > outlier_ratio_threshold:
            logger.warning(
                "DATA_QUALITY_ALERT for %s: Outlier ratio (%.2f%%) exceeds threshold (%.2f%%)",
                symbol,
                total_outlier_ratio * 100.0,
                float(outlier_ratio_threshold) * 100.0,
            )
