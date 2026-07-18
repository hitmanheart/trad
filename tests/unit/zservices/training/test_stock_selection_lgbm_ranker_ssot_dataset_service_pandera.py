"""
文件路径：tests/unit/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_pandera.py
文件名：test_stock_selection_lgbm_ranker_ssot_dataset_service_pandera.py
文件职责：
- 验证 stock_selection 训练前特征矩阵的 Pandera 只读接线；
- 锁定 warning-only + 统一可发现报告路径的行为；
- 确保不改变训练主链语义。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from share.types import ValidationIssue, ValidationReport, ValidationSeverity


def test_raw_selector_diagnostics_include_formal_stable_12d_horizon() -> None:
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    assert 12 in dataset_service._R1_FUTURE_RETURN_HORIZONS  # noqa: SLF001


def test_feature_matrix_pandera_alert_is_readonly_warning(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    monkeypatch.setattr(
        dataset_service,
        "validate_feature_matrix_contract",
        lambda data, feature_cols, enabled=None: ValidationReport(
            total_files=1,
            passed_files=0,
            warning_files=0,
            error_files=1,
            issues=[
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="Pandera schema 校验失败：f2",
                    file_path="",
                    details={"feature_cols": list(feature_cols)},
                )
            ],
            summary={"validator": "pandera"},
        ),
    )
    monkeypatch.setattr(
        dataset_service,
        "append_pandera_readonly_alert",
        lambda **kwargs: "runtime_data/tmp/pandera_readonly_alerts.jsonl",
    )

    caplog.set_level("WARNING")
    out = dataset_service._emit_pandera_feature_matrix_readonly_alert(
        feature_frame=pd.DataFrame({"f1": [1.0], "f2": [2.0]}),
        feature_cols=("f1", "f2"),
        as_of_date="2026-03-10",
        split="train",
    )

    assert out == "runtime_data/tmp/pandera_readonly_alerts.jsonl"
    assert "只读告警" in caplog.text
    assert "runtime_data/tmp/pandera_readonly_alerts.jsonl" in caplog.text


def test_feature_matrix_pandera_alert_can_disable_validation_per_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    calls: list[bool | None] = []

    def _fake_validate(data: pd.DataFrame, feature_cols: tuple[str, ...], enabled: bool | None = None) -> ValidationReport | None:
        calls.append(enabled)
        return None

    monkeypatch.setattr(dataset_service, "validate_feature_matrix_contract", _fake_validate)

    out = dataset_service._emit_pandera_feature_matrix_readonly_alert(
        feature_frame=pd.DataFrame({"f1": [1.0], "f2": [2.0]}),
        feature_cols=("f1", "f2"),
        as_of_date="2026-03-10",
        split="train",
        enabled=False,
    )

    assert out is None
    assert calls == [False]


def test_feature_matrix_pandera_alert_can_fail_fast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    monkeypatch.setattr(
        dataset_service,
        "validate_feature_matrix_contract",
        lambda data, feature_cols, enabled=None: ValidationReport(
            total_files=1,
            passed_files=0,
            warning_files=0,
            error_files=1,
            issues=[
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="Pandera schema 校验失败：f2",
                    file_path="",
                    details={"feature_cols": list(feature_cols)},
                )
            ],
            summary={"validator": "pandera"},
        ),
    )
    monkeypatch.setattr(
        dataset_service,
        "append_pandera_readonly_alert",
        lambda **kwargs: "runtime_data/tmp/pandera_readonly_alerts.jsonl",
    )

    with pytest.raises(ValueError, match="fail-fast"):
        dataset_service._emit_pandera_feature_matrix_readonly_alert(
            feature_frame=pd.DataFrame({"f1": [1.0], "f2": [2.0]}),
            feature_cols=("f1", "f2"),
            as_of_date="2026-03-10",
            split="train",
            strictness="fail-fast",
        )


def test_ranker_dataset_stats_expose_pandera_alert_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service as dataset_service

    monkeypatch.chdir(tmp_path)
    cfg = dataset_service.SSOTRankerDatasetConfig()

    stats = dataset_service._init_ranker_dataset_stats(  # noqa: SLF001
        cfg=cfg,
        daily_dir=tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily",
        snapshot_days=0,
        lookahead=6,
        purge_set_days=0,
    )

    assert str(stats["pandera_readonly_alerts_path"]).replace("\\", "/").endswith(
        "tmp/pandera_readonly_alerts.jsonl"
    )
    assert stats["pandera_validation_strictness"] == "warning-only"
