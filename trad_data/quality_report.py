import json
import logging
import os
from datetime import datetime
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)


class DataQualityReport:
    """生成和管理数据质量报告。"""

    def __init__(self, data_type: str, config: dict[str, Any]):
        self.report: dict[str, Any] = {
            "metadata": {
                "data_type": data_type,
                "report_time": datetime.now().isoformat(),
                "status": "processing",
            },
            "summary": {},
            "details": {},
        }
        self.config = config or {}
        self.enabled = self.config.get("enabled", False)

    def record_initial_state(self, df: pd.DataFrame) -> None:
        if not self.enabled:
            return
        self.report["summary"]["initial_rows"] = len(df)
        self.report["summary"]["initial_cols"] = len(df.columns)
        self.report["details"]["initial_columns"] = list(df.columns)

    def record_duplicates(self, before_count: int, after_count: int) -> None:
        if not self.enabled:
            return
        removed_count = int(before_count - after_count)
        self.report["summary"]["duplicates_removed"] = removed_count

    def record_missing_values(self, missing_info: dict[str, int]) -> None:
        if not self.enabled:
            return
        self.report["details"]["missing_values"] = {
            k: int(v) for k, v in (missing_info or {}).items()
        }
        total_missing = int(sum(self.report["details"]["missing_values"].values()))
        self.report["summary"]["total_missing_values"] = total_missing

    def record_outliers(self, outlier_info: dict[str, list[int]]) -> None:
        if not self.enabled:
            return
        # 仅记录数量，避免体量过大
        self.report["details"]["outliers_detected"] = {
            k: len(v or []) for k, v in (outlier_info or {}).items()
        }
        total_outliers = int(sum(self.report["details"]["outliers_detected"].values()))
        self.report["summary"]["total_outliers_detected"] = total_outliers

    def record_final_state(self, df: pd.DataFrame) -> None:
        if not self.enabled:
            return
        self.report["summary"]["final_rows"] = len(df)
        self.report["summary"]["final_cols"] = len(df.columns)
        self.report["metadata"]["status"] = "completed"

    def get_summary(self) -> dict[str, Any]:
        if not self.enabled:
            return {}
        summary = self.report.get("summary")
        if not isinstance(summary, dict):
            return {}
        initial_rows = int(summary.get("initial_rows", 0) or 0)
        initial_cols = int(summary.get("initial_cols", 0) or 0)
        total_missing = int(summary.get("total_missing_values", 0) or 0)
        total_outliers = int(summary.get("total_outliers_detected", 0) or 0)
        initial_cells = initial_rows * initial_cols
        if initial_cells > 0:
            summary["total_missing_ratio"] = total_missing / initial_cells
            summary["total_outlier_ratio"] = total_outliers / initial_cells
        else:
            summary["total_missing_ratio"] = 0.0
            summary["total_outlier_ratio"] = 0.0
        return dict(summary)

    def save(self) -> None:
        if not self.enabled:
            return
        report_path = self.config.get("path", "reports/data_quality")
        report_format = self.config.get("format", "json")
        os.makedirs(report_path, exist_ok=True)
        filename = f"{self.report['metadata']['data_type']}_"
        f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.{report_format}"
        filepath = os.path.join(report_path, filename)
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                json.dump(self.report, f, indent=4, ensure_ascii=False)
            logger.info("[DataQualityReport] Report saved to %s", filepath)
        except OSError as e:
            logger.error("[DataQualityReport] Error saving report to %s: %s", filepath, e)
        except (TypeError, ValueError) as e:
            logger.exception(
                "[DataQualityReport] An unexpected error occurred while saving report: %s",
                e,
            )
