"""
文件路径：tests/zservices/preflight/test_raw_snapshot_coverage_audit_service.py
文件名：test_raw_snapshot_coverage_audit_service.py
文件职责：覆盖 raw snapshot 覆盖审计服务的最小语义（facts-only、缺口统计、写盘）。
"""

from __future__ import annotations

from pathlib import Path


def _write_calendar(path: Path, *, open_days: list[str]) -> None:
    # csv: day,is_open
    lines = ["trade_date,is_open"]
    for d in open_days:
        lines.append(f"{d},1")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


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
    assert out_last.exists()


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
