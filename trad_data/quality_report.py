import json
import logging
import os
from collections.abc import Mapping, Sequence
from datetime import datetime

import pandas as pd

logger = logging.getLogger(__name__)

JsonDict = dict[str, object]


def _json_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _dict_field(payload: JsonDict, key: str) -> JsonDict:
    value = payload.get(key)
    if isinstance(value, dict):
        return value
    replacement: JsonDict = {}
    payload[key] = replacement
    return replacement


def _int_value(value: object) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, float | str):
        try:
            return int(value)
        except ValueError:
            return 0
    return 0


class DataQualityReport:
    """生成和管理数据质量报告。"""

    def __init__(self, data_type: str, config: Mapping[str, object]):
        self.report: JsonDict = {
            "metadata": {
                "data_type": data_type,
                "report_time": datetime.now().isoformat(),
                "status": "processing",
            },
            "summary": {},
            "details": {},
        }
        self.config: JsonDict = dict(config or {})
        self.enabled = bool(self.config.get("enabled", False))

    def record_initial_state(self, df: pd.DataFrame) -> None:
        if not self.enabled:
            return
        summary = _dict_field(self.report, "summary")
        details = _dict_field(self.report, "details")
        summary["initial_rows"] = len(df)
        summary["initial_cols"] = len(df.columns)
        details["initial_columns"] = list(df.columns)

    def record_duplicates(self, before_count: int, after_count: int) -> None:
        if not self.enabled:
            return
        removed_count = int(before_count - after_count)
        _dict_field(self.report, "summary")["duplicates_removed"] = removed_count

    def record_missing_values(self, missing_info: dict[str, int]) -> None:
        if not self.enabled:
            return
        details = _dict_field(self.report, "details")
        summary = _dict_field(self.report, "summary")
        missing_values = {k: int(v) for k, v in (missing_info or {}).items()}
        details["missing_values"] = missing_values
        total_missing = int(sum(missing_values.values()))
        summary["total_missing_values"] = total_missing

    def record_outliers(self, outlier_info: Mapping[str, Sequence[object]]) -> None:
        if not self.enabled:
            return
        details = _dict_field(self.report, "details")
        summary = _dict_field(self.report, "summary")
        # 仅记录数量，避免体量过大
        outliers_detected = {
            k: len(v or []) for k, v in (outlier_info or {}).items()
        }
        details["outliers_detected"] = outliers_detected
        total_outliers = int(sum(outliers_detected.values()))
        summary["total_outliers_detected"] = total_outliers

    def record_final_state(self, df: pd.DataFrame) -> None:
        if not self.enabled:
            return
        summary = _dict_field(self.report, "summary")
        metadata = _dict_field(self.report, "metadata")
        summary["final_rows"] = len(df)
        summary["final_cols"] = len(df.columns)
        metadata["status"] = "completed"

    def get_summary(self) -> JsonDict:
        if not self.enabled:
            return {}
        summary = _dict_field(self.report, "summary")
        initial_rows = _int_value(summary.get("initial_rows", 0))
        initial_cols = _int_value(summary.get("initial_cols", 0))
        total_missing = _int_value(summary.get("total_missing_values", 0))
        total_outliers = _int_value(summary.get("total_outliers_detected", 0))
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
        report_path = str(self.config.get("path", "reports/data_quality"))
        report_format = str(self.config.get("format", "json"))
        os.makedirs(report_path, exist_ok=True)
        metadata = _dict_field(self.report, "metadata")
        filename = f"{metadata.get('data_type', 'unknown')}_"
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
