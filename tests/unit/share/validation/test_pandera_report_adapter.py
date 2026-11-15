"""
文件路径：tests/unit/share/validation/test_pandera_report_adapter.py
文件名：test_pandera_report_adapter.py
文件职责：
- 验证共享 Pandera 契约层的最小 PoC 行为；
- 锁定统一验证入口对已注册 / 未注册 data_type 的保守接线语义；
- 确保未安装 Pandera 时不会误伤正式交易链。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from share.interfaces.i_unified_data_validation_service import ValidationRule
from share.types import ValidationIssue, ValidationReport, ValidationSeverity
from share.types.validation_types import ValidationResult
from share.validation.pandera_observability import (
    append_pandera_readonly_alert,
    get_pandera_readonly_alerts_path,
)
from share.validation.pandera_report_adapter import validate_dataframe_contract, validate_feature_matrix_contract
from share.validation.pandera_runtime import is_pandera_validation_enabled
from share.validation.pandera_schema_registry import get_registered_pandera_contract_names
from zservices.validation.validation_service import UnifiedDataValidationService
from zservices.validation.validation_service_factory import validation_service_factory


def _stock_ohlcv_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": [10.0, 10.5],
            "high": [10.8, 10.9],
            "low": [9.9, 10.2],
            "close": [10.4, 10.7],
            "volume": [1000.0, 1200.0],
        }
    )


def _fina_indicator_pit_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000002.SZ"],
            "pit_date": ["20240201", "20240201"],
            "ann_date": ["20240131", "20240115"],
            "end_date": ["20231231", "20231231"],
        }
    )


def _invalid_report() -> ValidationReport:
    return ValidationReport(
        total_files=1,
        passed_files=0,
        warning_files=0,
        error_files=1,
        issues=[
            ValidationIssue(
                severity=ValidationSeverity.ERROR,
                message="Pandera schema 校验失败：close",
                file_path="",
                details={"column": "close"},
            )
        ],
        summary={"validator": "pandera"},
    )


class _StubValidationRule(ValidationRule):
    def __init__(
        self,
        *,
        name: str,
        errors: list[str] | None = None,
        warnings: list[str] | None = None,
    ) -> None:
        self._name = name
        self._errors = errors or []
        self._warnings = warnings or []

    def validate(self, data: dict[str, object]) -> ValidationResult:
        if self._errors or self._warnings:
            return ValidationResult.create_invalid(
                errors=self._errors,
                warnings=self._warnings,
            )
        return ValidationResult.create_valid()

    def get_rule_name(self) -> str:
        return self._name


class _LegacyUnnamedValidationRule(ValidationRule):
    def validate(self, data: dict[str, object]) -> ValidationResult:
        return ValidationResult.create_valid()


def test_validate_dataframe_contract_accepts_valid_stock_ohlcv() -> None:
    report = validate_dataframe_contract(_stock_ohlcv_df(), "stock_ohlcv")

    assert report is not None
    assert report.is_valid is True
    assert report.error_files == 0
    assert report.summary["validator"] == "pandera"
    assert report.summary["contract_name"] == "stock_ohlcv"


def test_validate_dataframe_contract_rejects_invalid_stock_ohlcv_volume_and_range() -> None:
    df = _stock_ohlcv_df()
    df.loc[0, "volume"] = -1.0
    df.loc[1, "high"] = 10.6

    report = validate_dataframe_contract(df, "stock_ohlcv")

    assert report is not None
    assert report.is_valid is False
    assert report.error_files == 1
    assert report.summary["contract_name"] == "stock_ohlcv"
    assert len(report.issues) >= 1
    assert any("Pandera schema 校验失败" in issue.message for issue in report.issues)


def test_validate_dataframe_contract_rejects_future_ann_date_in_pit_snapshot() -> None:
    df = _fina_indicator_pit_df()
    df.loc[0, "ann_date"] = "20240202"

    report = validate_dataframe_contract(df, "fina_indicator_pit")

    assert report is not None
    assert report.is_valid is False
    assert report.error_files == 1
    assert report.summary["contract_name"] == "fina_indicator_pit"
    assert len(report.issues) >= 1


def test_validate_feature_matrix_contract_accepts_numeric_feature_frame() -> None:
    report = validate_feature_matrix_contract(
        pd.DataFrame({"f1": [1.0, None], "f2": [2.0, 3.0]}),
        ["f1", "f2"],
    )

    assert report is not None
    assert report.is_valid is True
    assert report.summary["contract_name"] == "stock_selection_feature_matrix"
    assert report.summary["feature_count"] == 2


def test_validate_feature_matrix_contract_rejects_non_numeric_feature_column() -> None:
    report = validate_feature_matrix_contract(
        pd.DataFrame({"f1": [1.0, 2.0], "f2": ["bad", "3.0"]}),
        ["f1", "f2"],
    )

    assert report is not None
    assert report.is_valid is False
    assert report.summary["contract_name"] == "stock_selection_feature_matrix"
    assert report.error_files == 1


def test_validate_dataframe_contract_returns_none_when_pandera_support_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("share.validation.pandera_report_adapter.has_pandera_support", lambda: False)

    report = validate_dataframe_contract(_stock_ohlcv_df(), "stock_ohlcv")

    assert report is None


def test_validate_dataframe_contract_returns_none_when_explicitly_disabled() -> None:
    report = validate_dataframe_contract(_stock_ohlcv_df(), "stock_ohlcv", enabled=False)

    assert report is None


def test_is_pandera_validation_enabled_defaults_true(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRAD_PANDERA_VALIDATION_ENABLED", raising=False)

    assert is_pandera_validation_enabled() is True


def test_is_pandera_validation_enabled_respects_env_false(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRAD_PANDERA_VALIDATION_ENABLED", "false")

    assert is_pandera_validation_enabled() is False


def test_append_pandera_readonly_alert_writes_jsonl(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"

    out = append_pandera_readonly_alert(
        source="demo.source",
        data_type="stock_ohlcv",
        contract_name="stock_ohlcv",
        report=_invalid_report(),
        extra={"demo": True},
        runtime_root=runtime_root,
    )

    assert out is not None
    path = get_pandera_readonly_alerts_path(runtime_root=runtime_root)
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["mode"] == "readonly_warning"
    assert payload["source"] == "demo.source"
    assert payload["data_type"] == "stock_ohlcv"
    assert payload["contract_name"] == "stock_ohlcv"
    assert payload["extra"]["demo"] is True


def test_unified_validation_service_keeps_unregistered_data_type_on_legacy_pass_path() -> None:
    service = UnifiedDataValidationService()

    report = service.validate_dataframe(_stock_ohlcv_df(), "stock")

    assert report.is_valid is True
    assert report.error_files == 0
    assert report.summary == {}


def test_unified_validation_service_can_disable_pandera_per_call() -> None:
    service = UnifiedDataValidationService()
    df = _stock_ohlcv_df()
    df.loc[0, "volume"] = -1.0

    report = service.validate_dataframe(df, "stock_ohlcv", pandera_enabled=False)

    assert report.is_valid is True
    assert report.error_files == 0
    assert report.summary == {}


def test_unified_validation_service_does_not_apply_registered_rules_by_default() -> None:
    service = UnifiedDataValidationService()
    service.register_validation_rule(
        _StubValidationRule(name="stub_warning_rule", warnings=["should stay disabled by default"]),
        ["stock"],
        priority=10,
    )

    report = service.validate_dataframe(_stock_ohlcv_df(), "stock")

    assert report.is_valid is True
    assert report.error_files == 0
    assert report.warning_files == 0
    assert report.summary == {}


def test_unified_validation_service_can_merge_registered_rule_issues_when_opted_in() -> None:
    service = UnifiedDataValidationService()
    service.register_validation_rule(
        _StubValidationRule(
            name="stub_merge_rule",
            errors=["rule error"],
            warnings=["rule warning"],
        ),
        ["stock"],
        priority=10,
    )

    report = service.validate_dataframe(
        _stock_ohlcv_df(),
        "stock",
        apply_registered_rules=True,
        registered_rule_row_limit=1,
    )

    assert report.is_valid is False
    assert report.error_files == 1
    assert any(issue.message == "rule error" for issue in report.issues)
    assert any(issue.message == "rule warning" for issue in report.issues)
    assert report.summary["validation_sources"] == ["registered_rules"]
    assert report.summary["registered_rule_count"] == 1
    assert report.summary["registered_rule_issues"] == 2


def test_unified_validation_service_unregisters_unnamed_rule_by_class_name() -> None:
    service = UnifiedDataValidationService()
    service.register_validation_rule(_LegacyUnnamedValidationRule(), ["stock"], priority=10)

    assert service.get_registered_rules("stock") == {"stock": ["_LegacyUnnamedValidationRule"]}

    service.unregister_validation_rule("_LegacyUnnamedValidationRule", ["stock"])

    assert service.get_registered_rules("stock") == {"stock": []}


def test_validation_service_factory_registered_rules_execute_only_when_explicitly_enabled() -> None:
    service = validation_service_factory.create_default_service()
    df = _stock_ohlcv_df()

    report_without_rules = service.validate_dataframe(df, "stock")
    report_with_rules = service.validate_dataframe(df, "stock", apply_registered_rules=True)

    assert report_without_rules.is_valid is True
    assert report_without_rules.summary == {}
    assert report_with_rules.is_valid is False
    assert report_with_rules.error_files == 1
    assert any("缺少必填字段: date" in issue.message for issue in report_with_rules.issues)
    validation_sources = report_with_rules.summary.get("validation_sources")
    registered_rule_count = report_with_rules.summary.get("registered_rule_count")
    assert isinstance(validation_sources, list)
    assert "registered_rules" in validation_sources
    assert isinstance(registered_rule_count, int)
    assert registered_rule_count >= 1


def test_unified_validation_service_uses_pandera_for_registered_data_type() -> None:
    service = UnifiedDataValidationService()
    df = _stock_ohlcv_df()
    df.loc[0, "volume"] = -1.0

    report = service.validate_dataframe(df, "stock_ohlcv")

    assert report.is_valid is False
    assert report.error_files == 1
    assert report.summary["validator"] == "pandera"
    assert report.summary["contract_name"] == "stock_ohlcv"


@pytest.mark.parametrize(
    ("data_type", "frame"),
    [
        ("share_capital", pd.DataFrame({"symbol": ["000001.SZ"], "date": ["20260714"], "total_shares": [10.0], "float_shares": [8.0], "total_market_value": [100.0], "float_market_value": [80.0]})),
        ("moneyflow_ind_ths", pd.DataFrame({"trade_date": ["20260714"], "ts_code": ["881001.TI"], "name": ["银行"], "net_amount": [1.0], "net_amount_rate": [0.1]})),
        ("moneyflow_cnt_ths", pd.DataFrame({"trade_date": ["20260714"], "ts_code": ["885001.TI"], "name": ["概念"], "net_amount": [1.0], "net_amount_rate": [0.1]})),
        ("ths_daily", pd.DataFrame({"trade_date": ["20260714"], "ts_code": ["881001.TI"], "close": [10.0], "high": [11.0], "low": [9.0]})),
        ("cyq_perf", pd.DataFrame({"trade_date": ["20260714"], "ts_code": ["000001.SZ"], "cost_15pct": [9.0], "cost_50pct": [10.0], "cost_85pct": [11.0], "winner_rate": [0.5]})),
    ],
)
def test_formal_market_data_types_are_registered_with_valid_pandera_contracts(data_type: str, frame: pd.DataFrame) -> None:
    assert data_type in get_registered_pandera_contract_names()
    report = validate_dataframe_contract(frame, data_type)
    assert report is not None
    assert report.is_valid is True


def test_weekly_rollup_window_schema_accepts_as_of_date_and_rejects_future_or_invalid_dates() -> None:
    frame = pd.DataFrame(
        {
            "lane": ["real_weekly"],
            "lane_label": ["真实周度"],
            "trader_type": ["stable"],
            "horizon": ["20d"],
            "weeks_requested": [4],
            "weeks_used": [1],
            "latest_week_end": ["2026-11-15"],
            "latest_as_of_date": ["2026-11-13"],
            "avg_rank_ic_mean": [0.1],
            "avg_ic_ir": [0.2],
            "avg_positive_rate": [0.5],
            "avg_coverage": [0.8],
            "avg_decile_spread": [0.01],
            "avg_topk_avg_return": [0.02],
            "avg_topk_q10_return": [-0.03],
            "worst_topk_max_loss": [-0.05],
            "total_sample_days": [5],
        }
    )

    valid_report = validate_dataframe_contract(
        frame,
        "stock_selection_quality_weekly_rollup_window_summaries",
        enabled=True,
    )
    assert valid_report is not None
    assert valid_report.is_valid is True

    for invalid_as_of_date in ("2026-11-16", "not-a-date"):
        invalid_frame = frame.assign(latest_as_of_date=invalid_as_of_date)
        invalid_report = validate_dataframe_contract(
            invalid_frame,
            "stock_selection_quality_weekly_rollup_window_summaries",
            enabled=True,
        )
        assert invalid_report is not None
        assert invalid_report.is_valid is False


@pytest.mark.parametrize("winner_rate", [0.0, 0.31, 1.0, 3.52, 83.11, 100.0])
def test_unified_validation_service_accepts_cyq_percentage_without_rescaling(winner_rate: float) -> None:
    frame = pd.DataFrame({
        "trade_date": ["20261016"], "ts_code": ["000001.SZ"],
        "cost_15pct": [10.2], "cost_50pct": [11.0], "cost_85pct": [11.6],
        "winner_rate": [winner_rate],
    })
    before = frame.copy(deep=True)

    report = UnifiedDataValidationService().validate_dataframe(frame, "cyq_perf", pandera_enabled=True)

    assert report.is_valid is True
    assert report.summary["contract_name"] == "cyq_perf"
    pd.testing.assert_frame_equal(frame, before)


@pytest.mark.parametrize("winner_rate", [-0.01, 100.04, 100.27, float("inf"), float("-inf"), float("nan")])
def test_unified_validation_service_reports_invalid_cyq_percentage_without_repair(winner_rate: float) -> None:
    frame = pd.DataFrame({
        "trade_date": ["20261016"], "ts_code": ["601225.SH"],
        "cost_15pct": [10.2], "cost_50pct": [11.0], "cost_85pct": [11.6],
        "winner_rate": [winner_rate],
    })
    before = frame.copy(deep=True)

    report = UnifiedDataValidationService().validate_dataframe(frame, "cyq_perf", pandera_enabled=True)

    assert report.is_valid is False
    assert report.error_files == 1
    assert any(isinstance(issue.details, dict) and issue.details.get("column") == "winner_rate"
               for issue in report.issues)
    pd.testing.assert_frame_equal(frame, before)
