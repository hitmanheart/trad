"""
This module defines the DataValidator class, which serves as a unified entry point for
data quality checks, orchestrating various validation and cleaning tools.
"""

import logging

from typing import Any, Dict, Tuple

import pandas as pd

from .missing_value_handler import MissingValueHandler
from .outlier_detector import OutlierDetector
from .quality_report import DataQualityReport

# Configure the logger for this module
logger = logging.getLogger(__name__)


class DataValidator:
    """
    A unified data validator that acts as a single entry point for data quality checks.
    It orchestrates MissingValueHandler, OutlierDetector, and DataQualityReport
    to provide a complete and configurable data validation workflow.
    """

    def __init__(self, data_type: str, config: Dict[str, Any]):
        """
        Initializes the DataValidator.

        Args:
            data_type (str): The type of data being processed (e.g., 'daily', 'fund_flow').
            config (Dict[str, Any]): The data quality configuration, typically from
                                     the 'data_quality' section of config.json.
        """
        self.data_type = data_type
        self.config = config
        self.is_enabled = config.get("enabled", False)

        # Initialize the report tool first, as it might be used even if other handlers are disabled.
        report_config = self.config.get("report", {})
        self.report = DataQualityReport(data_type, report_config)

        if not self.is_enabled:
            logger.info(f"[DataValidator] for data type '{self.data_type}' is disabled.")
            return

        # Initialize individual handlers based on the configuration
        mv_config = self.config.get("policies", {}).get("missing_values", {})
        if mv_config.get("enabled", False):
            self.missing_value_handler = MissingValueHandler(mv_config)
        else:
            self.missing_value_handler = None

        od_config = self.config.get("policies", {}).get("outliers", {})
        if od_config.get("enabled", False):
            self.outlier_detector = OutlierDetector(od_config)
        else:
            self.outlier_detector = None

    def validate(self, df: pd.DataFrame, symbol: str) -> Tuple[pd.DataFrame, DataQualityReport]:
        """
        Executes the full data validation workflow on the given DataFrame.

        Args:
            df (pd.DataFrame): The input DataFrame to be validated.
            symbol (str): The symbol being processed, used for logging.

        Returns:
            A tuple containing:
                - pd.DataFrame: The cleaned and validated DataFrame.
                - DataQualityReport: The quality report containing details of the validation.
        """
        if not self.is_enabled:
            logger.debug(f"[DataValidator] Validation skipped for '{self.data_type}' as it is disabled.")
            return df, self.report

        if df.empty:
            logger.warning(f"[DataValidator] Input DataFrame for '{self.data_type}' is empty. Skipping validation.")
            self.report.record_initial_state(df)
            self.report.record_final_state(df)
            return df, self.report

        logger.info(f"Starting data validation for '{self.data_type}'...")
        self.report.record_initial_state(df)

        df_clean = df.copy()

        # Step 1: Handle missing values
        if self.missing_value_handler:
            try:
                df_clean, missing_info = self.missing_value_handler.handle(df_clean)
                if missing_info:
                    self.report.record_missing_values(missing_info)
                    logger.warning(f"[DataValidator] Missing values found and handled for '{self.data_type}'.")
            except Exception as e:
                logger.error(
                    f"[DataValidator] Error during missing value handling for '{self.data_type}': {e}", exc_info=True
                )

        # Step 2: Detect and handle outliers
        if self.outlier_detector:
            try:
                df_clean, outlier_info = self.outlier_detector.handle(df_clean)
                if outlier_info:
                    self.report.record_outliers(outlier_info)
                    logger.warning(f"[DataValidator] Outliers found and handled for '{self.data_type}'.")
            except Exception as e:
                logger.error(
                    f"[DataValidator] Error during outlier detection for '{self.data_type}': {e}", exc_info=True
                )

        # Record the final state and save the report
        self.report.record_final_state(df_clean)
        self.report.save()
        self._check_and_warn(self.report, symbol)

        logger.info(f"Data validation for '{self.data_type}' completed.")

        return df_clean, self.report

    def _check_and_warn(self, report: DataQualityReport, symbol: str):
        """
        Checks the quality report against thresholds and logs warnings.
        """
        summary = report.get_summary()
        thresholds = self.config.get("warning_thresholds", {})

        missing_ratio_threshold = thresholds.get("total_missing_ratio", 0.1)  # 10%
        outlier_ratio_threshold = thresholds.get("total_outlier_ratio", 0.05)  # 5%

        if summary.get("total_missing_ratio", 0) > missing_ratio_threshold:
            logger.warning(
                f"DATA_QUALITY_ALERT for {symbol}: "
                f"Missing value ratio ({summary['total_missing_ratio']:.2%}) "
                f"exceeds threshold ({missing_ratio_threshold:.2%})"
            )

        if summary.get("total_outlier_ratio", 0) > outlier_ratio_threshold:
            logger.warning(
                f"DATA_QUALITY_ALERT for {symbol}: "
                f"Outlier ratio ({summary['total_outlier_ratio']:.2%}) "
                f"exceeds threshold ({outlier_ratio_threshold:.2%})"
            )
