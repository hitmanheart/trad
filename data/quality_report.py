import json
import os

from datetime import datetime
from typing import Any, Dict, List

import pandas as pd


class DataQualityReport:
    """
    A class to generate and manage a structured data quality report.
    """

    def __init__(self, data_type: str, config: Dict[str, Any]):
        """
        Initializes the DataQualityReport.

        Args:
            data_type (str): The type of data being processed (e.g., 'daily', '15min').
            config (Dict[str, Any]): The reporting configuration, typically from `data_quality.report`.
        """
        self.report = {
            "metadata": {"data_type": data_type, "report_time": datetime.now().isoformat(), "status": "processing"},
            "summary": {},
            "details": {},
        }
        self.config = config
        self.enabled = config.get("enabled", False)

    def record_initial_state(self, df: pd.DataFrame):
        """Records the initial state of the DataFrame."""
        if not self.enabled:
            return
        self.report["summary"]["initial_rows"] = len(df)
        self.report["summary"]["initial_cols"] = len(df.columns)
        self.report["details"]["initial_columns"] = df.columns.tolist()

    def record_duplicates(self, before_count: int, after_count: int):
        """Records the number of duplicate rows found and removed."""
        if not self.enabled:
            return
        removed_count = before_count - after_count
        self.report["summary"]["duplicates_removed"] = removed_count

    def record_missing_values(self, missing_info: Dict[str, int]):
        """Records information about missing values."""
        if not self.enabled:
            return
        self.report["details"]["missing_values"] = missing_info
        self.report["summary"]["total_missing_values"] = sum(missing_info.values())

    def record_outliers(self, outlier_info: Dict[str, List[int]]):
        """Records information about detected outliers."""
        if not self.enabled:
            return
        self.report["details"]["outliers_detected"] = {k: len(v) for k, v in outlier_info.items()}
        self.report["summary"]["total_outliers_detected"] = sum(len(v) for v in outlier_info.values())

    def record_final_state(self, df: pd.DataFrame):
        """Records the final state of the DataFrame."""
        if not self.enabled:
            return
        self.report["summary"]["final_rows"] = len(df)
        self.report["summary"]["final_cols"] = len(df.columns)
        self.report["metadata"]["status"] = "completed"

    def get_summary(self) -> Dict[str, Any]:
        """
        Calculates final summary metrics and returns the summary dictionary.
        """
        if not self.enabled:
            return {}

        initial_rows = self.report["summary"].get("initial_rows", 0)
        if initial_rows > 0:
            total_missing = self.report["summary"].get("total_missing_values", 0)
            initial_cells = initial_rows * self.report["summary"].get("initial_cols", 0)
            if initial_cells > 0:
                self.report["summary"]["total_missing_ratio"] = total_missing / initial_cells
            else:
                self.report["summary"]["total_missing_ratio"] = 0.0

            total_outliers = self.report["summary"].get("total_outliers_detected", 0)
            if initial_cells > 0:
                self.report["summary"]["total_outlier_ratio"] = total_outliers / initial_cells
            else:
                self.report["summary"]["total_outlier_ratio"] = 0.0
        else:
            self.report["summary"]["total_missing_ratio"] = 0.0
            self.report["summary"]["total_outlier_ratio"] = 0.0

        return self.report.get("summary", {})

    def save(self):
        """Saves the report to a file if enabled."""
        if not self.enabled:
            return

        report_path = self.config.get("path", "reports/data_quality")
        report_format = self.config.get("format", "json")

        os.makedirs(report_path, exist_ok=True)

        filename = f"{self.report['metadata']['data_type']}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{report_format}"
        filepath = os.path.join(report_path, filename)

        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(self.report, f, indent=4, ensure_ascii=False)
            print(f"[DataQualityReport] Report saved to {filepath}")
        except OSError as e:
            print(f"[DataQualityReport] Error saving report to {filepath}: {e}")
