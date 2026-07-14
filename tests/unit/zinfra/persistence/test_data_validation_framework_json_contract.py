"""
文件路径：tests/unit/zinfra/persistence/test_data_validation_framework_json_contract.py
文件名：test_data_validation_framework_json_contract.py
文件职责：覆盖 DataValidationFramework 的 JsonDict 旧接口与日期连续性报告边界，防止回退到开放类型。
"""

from __future__ import annotations

from typing import get_type_hints

import pandas as pd

from share.types import ValidationLevel
from zinfra.persistence.data_validation_framework import DataValidationFramework, JsonDict


def test_data_validation_framework_annotations_do_not_regress() -> None:
    assert get_type_hints(DataValidationFramework.validate_dataframe)["return"] == JsonDict

    framework = DataValidationFramework()
    assert isinstance(framework.validation_rules, dict)


def test_validate_dataframe_legacy_payload_is_json_like() -> None:
    framework = DataValidationFramework()
    payload = framework.validate_dataframe(
        pd.DataFrame(
            {
                "date": ["2026-01-01"],
                "open": [1.0],
                "high": [1.0],
                "low": [1.0],
                "close": [1.0],
                "volume": [100],
            },
        ),
    )

    assert payload == {"missing_values": {}, "validation_issues": []}


def test_comprehensive_report_preserves_large_gap_warning() -> None:
    framework = DataValidationFramework(validation_level=ValidationLevel.COMPREHENSIVE)
    report = framework.validate_dataframe_report(
        pd.DataFrame(
            {
                "date": ["2026-01-01", "2026-01-20"],
                "open": [1.0, 1.0],
                "high": [1.0, 1.0],
                "low": [1.0, 1.0],
                "close": [1.0, 1.0],
                "volume": [100, 100],
            },
        ),
    )

    assert report.warning_files == 1
    assert any(issue.message == "发现较大日期间隔" for issue in report.issues)


def test_storage_directory_validation_does_not_impose_ohlcv_columns(tmp_path) -> None:
    path = tmp_path / "share_capital.csv"
    pd.DataFrame({"symbol": ["000001.SZ"], "date": ["20260714"]}).to_csv(path, index=False)

    report = DataValidationFramework().validate_data_directory(tmp_path)

    assert report.total_files == 1
    assert report.error_files == 0
