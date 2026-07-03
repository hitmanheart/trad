"""
文件路径：tests/unit/zservices/test_trading_plan_offline_evaluation_pandera.py
文件名：test_trading_plan_offline_evaluation_pandera.py
文件职责：
- 验证 trading_plan_offline_eval 结果摘要表的 Pandera 只读接线；
- 锁定 warning-only / fail-fast / 可关闭 的统一行为；
- 避免在 offline_eval 阶段再引入第二套验证主链。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from share.types import ValidationIssue, ValidationReport, ValidationSeverity


class _DummyCalendarService:
    def __init__(self, trading_days: list[str]) -> None:
        self._trading_days = list(trading_days)

    def is_trading_day(self, day: str) -> bool:
        return str(day) in set(self._trading_days)

    def get_trading_days(self, *, start_date: str, end_date: str) -> SimpleNamespace:
        days = [d for d in self._trading_days if str(start_date) <= d <= str(end_date)]
        return SimpleNamespace(source="unit_test", cache_hit=True, error_message="", trading_days=days)


def _write_plan(*, path: Path, symbols: list[str]) -> None:
    payload = {
        "signals": [{"symbol": s, "target_position": 0.1} for s in symbols],
        "trading_plan": {"orders": [], "total_value": 0.0, "status": "success"},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _patch_offline_eval_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc

    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: _DummyCalendarService(["2026-01-01", "2026-01-02", "2026-01-03"]),
    )
    monkeypatch.setattr(
        svc,
        "_resolve_cost_model_for_report",
        lambda **kwargs: type("CostModel", (), {"commission": 0.0, "slippage": 0.0, "source": "test"})(),
    )
    monkeypatch.setattr(svc, "UnifiedTrainingEvaluator", lambda: object())
    monkeypatch.setattr(svc, "_filter_universe_for_calendar_alignment", lambda **kwargs: (list(kwargs["universe"]), []))
    monkeypatch.setattr(svc, "_run_backtest_via_unified", lambda *args, **kwargs: object())
    monkeypatch.setattr(svc, "_extract_engine_facts", lambda result: {})
    monkeypatch.setattr(svc, "compute_basic_metrics", lambda result: {"success": True, "annual_return": 0.1})
    monkeypatch.setattr(
        svc,
        "_extract_execution_diagnostics",
        lambda *, result, signals_by_date, window_end: {"success": True, "facts_only": True, "window_end": window_end},
    )


def _report_inputs(report: dict[str, Any]) -> dict[str, Any]:
    inputs = report.get("inputs")
    assert isinstance(inputs, dict)
    return inputs


def _build_plan_root(tmp_path: Path) -> Path:
    plan_root = tmp_path / "plans_root"
    for d in ["2026-01-01", "2026-01-02", "2026-01-03"]:
        _write_plan(path=plan_root / d / "trading_plan_explorer.json", symbols=["A"])
    return plan_root


def test_offline_eval_pandera_warning_is_readonly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc

    _patch_offline_eval_runtime(monkeypatch)
    plan_root = _build_plan_root(tmp_path)

    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_report_generators.validate_dataframe_contract",
        lambda data, data_type, enabled=None: ValidationReport(
            total_files=1,
            passed_files=0,
            warning_files=0,
            error_files=1,
            issues=[
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="Pandera schema 校验失败：plan_coverage_ratio",
                    file_path="",
                    details={"data_type": data_type, "enabled": enabled},
                )
            ],
            summary={"validator": "pandera"},
        ),
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_report_generators.append_pandera_readonly_alert",
        lambda **kwargs: "runtime_data/tmp/pandera_readonly_alerts.jsonl",
    )

    caplog.set_level(logging.WARNING)
    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["explorer"],
        horizons=[3],
        index_symbol=None,
        write=False,
    )

    inputs = _report_inputs(report)
    assert inputs["pandera_validation_strictness"] == "warning-only"
    assert str(inputs["pandera_readonly_alerts_path"]).replace("\\", "/").endswith("tmp/pandera_readonly_alerts.jsonl")
    assert "只读告警" in caplog.text
    assert "runtime_data/tmp/pandera_readonly_alerts.jsonl" in caplog.text


def test_offline_eval_can_disable_pandera_per_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc

    _patch_offline_eval_runtime(monkeypatch)
    plan_root = _build_plan_root(tmp_path)

    calls: list[bool | None] = []

    def _fake_validate(data: Any, data_type: str, enabled: bool | None = None) -> ValidationReport | None:
        calls.append(enabled)
        return None

    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_report_generators.validate_dataframe_contract",
        _fake_validate,
    )

    report = svc.generate_trading_plan_offline_evaluation_report(
        plan_root=str(plan_root),
        trader_types=["explorer"],
        horizons=[3],
        index_symbol=None,
        write=False,
        pandera_enabled=False,
    )

    assert isinstance(report, dict)
    assert calls == [False]


def test_offline_eval_can_fail_fast_on_pandera_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc

    _patch_offline_eval_runtime(monkeypatch)
    plan_root = _build_plan_root(tmp_path)

    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_report_generators.validate_dataframe_contract",
        lambda data, data_type, enabled=None: ValidationReport(
            total_files=1,
            passed_files=0,
            warning_files=0,
            error_files=1,
            issues=[
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="Pandera schema 校验失败：plan_coverage_ratio",
                    file_path="",
                    details={"data_type": data_type, "enabled": enabled},
                )
            ],
            summary={"validator": "pandera"},
        ),
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service_modules.trading_plan_offline_evaluation_service_report_generators.append_pandera_readonly_alert",
        lambda **kwargs: "runtime_data/tmp/pandera_readonly_alerts.jsonl",
    )

    with pytest.raises(ValueError, match="fail-fast"):
        svc.generate_trading_plan_offline_evaluation_report(
            plan_root=str(plan_root),
            trader_types=["explorer"],
            horizons=[3],
            index_symbol=None,
            write=False,
            pandera_strictness="fail-fast",
        )
