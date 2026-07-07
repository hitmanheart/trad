"""
文件路径：tests/zservices/preflight/test_raw_snapshot_coverage_audit_service.py
文件名：test_raw_snapshot_coverage_audit_service.py
文件职责：覆盖 raw snapshot 覆盖审计服务的最小语义（facts-only、缺口统计、写盘）。
"""

from __future__ import annotations

from pathlib import Path
from typing import get_type_hints


def _write_calendar(path: Path, *, open_days: list[str]) -> None:
    # csv: day,is_open
    lines = ["trade_date,is_open"]
    for d in open_days:
        lines.append(f"{d},1")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_raw_snapshot_coverage_audit_public_return_contract_is_typed() -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        RawSnapshotCoveragePayload,
        generate_raw_snapshot_coverage_audit_report,
    )

    assert get_type_hints(generate_raw_snapshot_coverage_audit_report)["return"] is RawSnapshotCoveragePayload


def test_raw_snapshot_coverage_audit_calendar_missing(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DatasetSpec,
        generate_raw_snapshot_coverage_audit_report,
    )

    out_last = tmp_path / "runtime_data" / "raw_snapshot_coverage_last.json"
    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260103",
        lookback_years=0.1,
        write=True,
        root_dir=tmp_path,
        calendar_ssot=tmp_path / "trad_data" / "unified" / "trading_calendar.csv",
        out_last=out_last,
        datasets=[
            DatasetSpec(
                key="stock_daily_snapshot",
                rel_dir="trad_data/unified/raw/stock/stock_daily/daily",
                filename_regex=r"^(\d{8})_stock_daily\.csv$",
                required_each_open_day=True,
                note="test",
            )
        ],
    )

    assert payload["status"] == "error"
    assert out_last.exists()


def test_raw_snapshot_coverage_audit_counts_required_only(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DatasetSpec,
        generate_raw_snapshot_coverage_audit_report,
    )

    cal = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(cal, open_days=["20260101", "20260102", "20260103"])

    required_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    required_dir.mkdir(parents=True, exist_ok=True)
    (required_dir / "20260101_stock_daily.csv").write_text("x\n", encoding="utf-8")
    (required_dir / "20260102_stock_daily.csv").write_text("x\n", encoding="utf-8")
    # 20260103 intentionally missing -> required missing=1

    optional_dir = tmp_path / "trad_data" / "unified" / "raw" / "dragon_tiger"
    optional_dir.mkdir(parents=True, exist_ok=True)
    # optional missing should not contribute to missing_required_total

    out_last = tmp_path / "runtime_data" / "raw_snapshot_coverage_last.json"
    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260103",
        lookback_years=0.1,
        write=True,
        root_dir=tmp_path,
        calendar_ssot=cal,
        out_last=out_last,
        datasets=[
            DatasetSpec(
                key="stock_daily_snapshot",
                rel_dir="trad_data/unified/raw/stock/stock_daily/daily",
                filename_regex=r"^(\d{8})_stock_daily\.csv$",
                required_each_open_day=True,
                note="required",
            ),
            DatasetSpec(
                key="dragon_tiger_snapshot",
                rel_dir="trad_data/unified/raw/dragon_tiger",
                filename_regex=r"^(\d{8})_dragon_tiger\.csv$",
                required_each_open_day=False,
                note="optional",
            ),
        ],
    )

    assert payload["status"] == "success"
    assert (payload.get("summary") or {}).get("missing_required_total") == 1
    assert (payload.get("summary") or {}).get("latest_expected_open_day") == "20260103"
    assert (payload.get("summary") or {}).get("missing_required_latest_expected_total") == 1
    assert (payload.get("summary") or {}).get("datasets_missing_latest_expected") == ["stock_daily_snapshot"]
    assert out_last.exists()


def test_raw_snapshot_coverage_audit_separates_historical_and_latest_gap(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DatasetSpec,
        generate_raw_snapshot_coverage_audit_report,
    )

    cal = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(cal, open_days=["20260101", "20260102", "20260103"])

    required_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stk_limit" / "daily"
    required_dir.mkdir(parents=True, exist_ok=True)
    # Historical gap remains visible, but latest expected open day is present.
    (required_dir / "20260102_stk_limit.csv").write_text("x\n", encoding="utf-8")
    (required_dir / "20260103_stk_limit.csv").write_text("x\n", encoding="utf-8")

    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260103",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=cal,
        datasets=[
            DatasetSpec(
                key="stk_limit_snapshot",
                rel_dir="trad_data/unified/raw/stock/stk_limit/daily",
                filename_regex=r"^(\d{8})_stk_limit\.csv$",
                required_each_open_day=True,
                note="required",
            )
        ],
    )

    summary = payload.get("summary") or {}
    dataset = (payload.get("datasets") or [])[0]
    assert summary.get("missing_required_total") == 1
    assert summary.get("missing_required_latest_expected_total") == 0
    assert summary.get("datasets_missing_latest_expected") == []
    assert dataset.get("missing_days_if_small") == ["20260101"]
    assert dataset.get("missing_latest_expected_open_day") is False
    assert dataset.get("missing_trailing_open_days") == ["20260101"]


def test_raw_snapshot_coverage_audit_includes_d_stage_sector_moneyflow_datasets() -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import DATASETS_DEFAULT

    keys = {spec.key for spec in DATASETS_DEFAULT}
    required_map = {spec.key: bool(spec.required_each_open_day) for spec in DATASETS_DEFAULT}
    assert "ths_daily_snapshot" in keys
    assert "ths_industry_moneyflow_snapshot" in keys
    assert "ths_concept_moneyflow_snapshot" in keys
    assert required_map["ths_daily_snapshot"] is True
    assert required_map["ths_industry_moneyflow_snapshot"] is True
    assert required_map["ths_concept_moneyflow_snapshot"] is True
    assert required_map["stk_limit_snapshot"] is True
    assert required_map["suspend_snapshot"] is True
    assert required_map["adj_factor_snapshot"] is True
    assert required_map["margin_detail_snapshot"] is False


def test_raw_snapshot_coverage_audit_uses_macro_yearly_layout(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DatasetSpec,
        generate_raw_snapshot_coverage_audit_report,
    )

    cal = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(cal, open_days=["20260703"])
    macro_dir = tmp_path / "trad_data" / "unified" / "raw" / "macro" / "yearly"
    macro_dir.mkdir(parents=True, exist_ok=True)
    (macro_dir / "2025_macro.csv").write_text(
        "period,indicator_name,value\n202501,m2_yoy,7.0\n",
        encoding="utf-8",
    )
    (macro_dir / "2026_macro.csv").write_text(
        "period,indicator_name,value\n20260703,shibor_3m,1.4\n",
        encoding="utf-8",
    )
    old_dir = tmp_path / "trad_data" / "unified" / "raw" / "macro"
    (old_dir / "20260704_macro.csv").write_text(
        "period,indicator_name,value\n20260704,legacy,1\n",
        encoding="utf-8",
    )

    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260703",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=cal,
        datasets=[
            DatasetSpec(
                key="stock_daily_snapshot",
                rel_dir="trad_data/unified/raw/stock/stock_daily/daily",
                filename_regex=r"^(\d{8})_stock_daily\.csv$",
                required_each_open_day=True,
                note="required",
            )
        ],
    )

    macro = payload["macro"]
    assert macro["key"] == "macro_yearly"
    assert macro["storage_layout"] == "macro_yearly"
    assert macro["available_years"] == ["2025", "2026"]
    assert macro["current_year_present"] is True
    assert macro["latest_available_period"] == "20260703"


def test_raw_snapshot_coverage_audit_reports_rl_raw_env_fact_readiness(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DatasetSpec,
        generate_raw_snapshot_coverage_audit_report,
    )

    cal = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(cal, open_days=["20260101", "20260102", "20260103"])

    stock_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    stock_dir.mkdir(parents=True, exist_ok=True)
    for day in ["20260101", "20260102", "20260103"]:
        (stock_dir / f"{day}_stock_daily.csv").write_text("x\n", encoding="utf-8")

    breadth_dir = tmp_path / "runtime_data" / "market_breadth_daily_history"
    breadth_dir.mkdir(parents=True, exist_ok=True)
    (breadth_dir / "2026-01-03_demo_market_breadth_daily.json").write_text("{}", encoding="utf-8")

    out_last = tmp_path / "runtime_data" / "raw_snapshot_coverage_last.json"
    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260103",
        lookback_years=0.1,
        write=True,
        root_dir=tmp_path,
        calendar_ssot=cal,
        out_last=out_last,
        datasets=[
            DatasetSpec(
                key="stock_daily_snapshot",
                rel_dir="trad_data/unified/raw/stock/stock_daily/daily",
                filename_regex=r"^(\d{8})_stock_daily\.csv$",
                required_each_open_day=True,
                note="required",
            )
        ],
    )

    breadth = payload["market_breadth_history"]
    readiness = payload["rl_raw_env_facts_readiness"]
    sector_global = payload["sector_global_snapshots"]
    assert breadth["status"] == "sparse"
    assert breadth["present_in_window"] == 1
    assert "raw_breadth_history_sparse" in readiness["blockers"]
    assert "sector_global_snapshots_missing" in readiness["blockers"]
    assert sector_global["status"] == "missing"
    assert readiness["no_training_or_trading_behavior_change"] is True
