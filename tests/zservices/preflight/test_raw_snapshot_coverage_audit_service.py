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


def test_raw_snapshot_coverage_audit_lists_every_registered_data_type(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        generate_raw_snapshot_coverage_audit_report,
    )

    cal = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(cal, open_days=["20260828"])
    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260828",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=cal,
        datasets=[],
    )

    inventory = payload["registered_data_types"]
    assert set(inventory) == {data_type.value for data_type in DataType}
    assert inventory["news"]["status"] == "external_runtime_only"
    assert inventory["policy"]["status"] == "external_runtime_only"
    assert "Tushare MCP 加一次有界原生网页搜索" in str(inventory["news"]["note"])
    assert "Tushare MCP 加一次有界原生网页搜索" in str(inventory["policy"]["note"])
    assert inventory["index_minute_30m"]["status"] == "retired_not_auto_repair"
    assert inventory["fina_indicator"]["storage_mode"] == "period_based"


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
    (required_dir / "20260103_stock_daily.csv").touch()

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
    summary = payload["summary"]
    assert summary["missing_required_total"] == 1
    assert summary["latest_expected_open_day"] == "20260103"
    assert summary["missing_required_latest_expected_total"] == 1
    assert summary["datasets_missing_latest_expected"] == ["stock_daily_snapshot"]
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

    summary = payload["summary"]
    datasets = payload["datasets"]
    assert summary["missing_required_total"] == 1
    assert summary["missing_required_latest_expected_total"] == 0
    assert summary["datasets_missing_latest_expected"] == []
    assert datasets
    dataset = datasets[0]
    assert dataset["missing_days_if_small"] == ["20260101"]
    assert dataset["missing_latest_expected_open_day"] is False
    assert dataset["missing_trailing_open_days"] == ["20260101"]

    gate_report = generate_raw_snapshot_coverage_audit_report(
        end_day="20260103",
        lookback_years=0.0,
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
        include_related_facts=False,
    )
    gate_summary = gate_report["summary"]
    assert gate_summary["missing_required_total"] == 0
    assert gate_summary["missing_required_latest_expected_total"] == 0
    assert gate_summary["missing_required_tail5_total"] == 1
    assert gate_report["datasets"][0]["missing_trailing_open_days"] == ["20260101"]
    assert "rl_raw_env_facts_readiness" not in gate_report
    assert "rl_raw_env_facts_readiness" in payload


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
    assert "cyq_perf_snapshot" in keys
    assert required_map["cyq_perf_snapshot"] is True
    assert required_map["margin_detail_snapshot"] is False


def test_raw_snapshot_coverage_treats_partial_ths_daily_as_missing(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DATASETS_DEFAULT,
        generate_raw_snapshot_coverage_audit_report,
    )

    calendar = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(calendar, open_days=["20260827", "20260828"])
    index_dir = tmp_path / "trad_data" / "unified" / "raw" / "sector" / "ths_index"
    index_dir.mkdir(parents=True)
    codes = [f"885{i:03d}.TI" for i in range(10)]
    (index_dir / "ths_index_20260823.csv").write_text(
        "ts_code\n" + "\n".join(codes) + "\n",
        encoding="utf-8",
    )
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "sector" / "ths_daily" / "daily"
    daily_dir.mkdir(parents=True)
    (daily_dir / "20260827_ths_daily.csv").write_text(
        "ts_code\n" + "\n".join(codes[:5]) + "\n",
        encoding="utf-8",
    )
    (daily_dir / "20260828_ths_daily.csv").write_text(
        "ts_code\n" + "\n".join(codes[:9]) + "\n",
        encoding="utf-8",
    )

    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260828",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=calendar,
        datasets=[spec for spec in DATASETS_DEFAULT if spec.key == "ths_daily_snapshot"],
    )

    row = payload["datasets"][0]
    assert row["missing_days_if_small"] == ["20260827"]
    assert row["latest_present_day"] == "20260828"
    assert payload["summary"]["missing_required_total"] == 1


def test_raw_snapshot_coverage_treats_partial_cyq_perf_as_missing(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DATASETS_DEFAULT,
        generate_raw_snapshot_coverage_audit_report,
    )

    calendar = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(calendar, open_days=["20260828"])
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True)
    (runtime_dir / "stock_pool_last.json").write_text(
        '{"stock_count": 10}\n',
        encoding="utf-8",
    )
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "cyq_perf" / "daily"
    daily_dir.mkdir(parents=True)
    (daily_dir / "20260828_cyq_perf.csv").write_text(
        "trade_date,ts_code\n20260828,000001.SZ\n",
        encoding="utf-8",
    )

    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260828",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=calendar,
        datasets=[spec for spec in DATASETS_DEFAULT if spec.key == "cyq_perf_snapshot"],
    )

    row = payload["datasets"][0]
    assert row["missing_days_if_small"] == ["20260828"]
    assert payload["summary"]["missing_required_total"] == 1


def test_raw_snapshot_coverage_rejects_cyq_missing_exchange_at_high_ratio(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DATASETS_DEFAULT,
        generate_raw_snapshot_coverage_audit_report,
    )

    calendar = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(calendar, open_days=["20260828"])
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True)
    (runtime_dir / "stock_pool_last.json").write_text(
        '{"stock_count": 100}\n',
        encoding="utf-8",
    )
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "cyq_perf" / "daily"
    daily_dir.mkdir(parents=True)
    rows = [*(f"20260828,60{i:04d}.SH" for i in range(50)), *(f"20260828,00{i:04d}.SZ" for i in range(50))]
    (daily_dir / "20260828_cyq_perf.csv").write_text(
        "trade_date,ts_code\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
    )

    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260828",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=calendar,
        datasets=[spec for spec in DATASETS_DEFAULT if spec.key == "cyq_perf_snapshot"],
    )

    row = payload["datasets"][0]
    assert row["missing_days_if_small"] == ["20260828"]
    assert payload["summary"]["missing_required_total"] == 1


def test_raw_snapshot_coverage_uses_exact_cyq_symbols_when_supplied(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DATASETS_DEFAULT,
        generate_raw_snapshot_coverage_audit_report,
    )

    calendar = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(calendar, open_days=["20260828"])
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "cyq_perf" / "daily"
    daily_dir.mkdir(parents=True)
    (daily_dir / "20260828_cyq_perf.csv").write_text(
        "trade_date,ts_code\n"
        "20260828,600001.SH\n"
        "20260828,000001.SZ\n"
        "20260828,830001.BJ\n",
        encoding="utf-8",
    )

    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260828",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=calendar,
        cyq_expected_symbols=["600001.SH", "000001.SZ", "830001.BJ"],
        datasets=[spec for spec in DATASETS_DEFAULT if spec.key == "cyq_perf_snapshot"],
    )

    row = payload["datasets"][0]
    assert row["latest_coverage_status"] == "complete"
    assert row["present_in_window"] == 1
    assert row["missing_days_if_small"] == []


def test_raw_snapshot_coverage_does_not_call_count_only_complete(tmp_path: Path) -> None:
    from zservices.data.core.cyq_perf_completeness import assess_cyq_perf_codes

    result = assess_cyq_perf_codes(
        observed_codes=["600001.SH", "000001.SZ", "830001.BJ"],
        expected_count=3,
        trade_date="20260828",
    )

    assert result["status"] == "count_only"
    assert result["overlap_count"] == 3


def test_raw_snapshot_coverage_keeps_pre_reference_ths_history_as_present(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DATASETS_DEFAULT,
        generate_raw_snapshot_coverage_audit_report,
    )

    calendar = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(calendar, open_days=["20250102"])
    daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "sector" / "ths_daily" / "daily"
    daily_dir.mkdir(parents=True)
    (daily_dir / "20250102_ths_daily.csv").write_text(
        "ts_code\n885001.TI\n",
        encoding="utf-8",
    )

    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20250102",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=calendar,
        datasets=[spec for spec in DATASETS_DEFAULT if spec.key == "ths_daily_snapshot"],
    )

    row = payload["datasets"][0]
    assert row["missing_in_window"] == 0
    assert row["latest_present_day"] == "20250102"


def test_raw_snapshot_coverage_audits_margin_exchange_completeness(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DATASETS_DEFAULT,
        generate_raw_snapshot_coverage_audit_report,
    )

    calendar = tmp_path / "calendar.csv"
    calendar.write_text("20260812,1\n20260813,1\n20260827,1\n", encoding="utf-8")
    margin_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "margin" / "daily"
    margin_dir.mkdir(parents=True)
    header = "symbol,date,margin_balance\n"
    (margin_dir / "20260812_margin.csv").write_text(header + "920000.BJ,20260812,1\n", encoding="utf-8")
    (margin_dir / "20260813_margin.csv").write_text(
        header + "600000.SH,20260813,1\n000001.SZ,20260813,1\n920000.BJ,20260813,1\n",
        encoding="utf-8",
    )
    (margin_dir / "20260827_margin.csv").write_text(
        header + "600000.SH,20260827,1\n920000.BJ,20260827,1\n",
        encoding="utf-8",
    )
    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260827",
        lookback_years=1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=calendar,
        datasets=[spec for spec in DATASETS_DEFAULT if spec.key == "margin_detail_snapshot"],
    )
    row = payload["datasets"][0]
    assert row["latest_record_count"] == 2
    assert row["latest_exchange_coverage"] == ["BJ", "SH"]
    assert row["latest_missing_exchanges"] == ["SZ"]
    assert row["latest_coverage_status"] == "partial"
    assert row["trailing_coverage_status"]["20260812"] == "partial"
    assert row["trailing_coverage_status"]["20260813"] == "complete"
    assert row["trailing_missing_exchanges"]["20260813"] == []
    assert row["trailing_coverage_status"]["20260827"] == "partial"
    assert payload["registered_data_types"]["margin"]["status"] == "partial"


def test_raw_snapshot_coverage_margin_note_matches_active_selector_boundary(
    tmp_path: Path,
) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DATASETS_DEFAULT,
        generate_raw_snapshot_coverage_audit_report,
    )

    calendar = tmp_path / "calendar.csv"
    calendar.write_text("20260828,1\n", encoding="utf-8")
    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260828",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=calendar,
        datasets=[spec for spec in DATASETS_DEFAULT if spec.key == "margin_detail_snapshot"],
    )

    note = str(payload["datasets"][0]["note"])
    assert "现役 LGBM selector 的可选特征输入" in note
    assert "日更非阻塞" in note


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


def test_raw_snapshot_coverage_audits_partial_period_snapshot(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        generate_raw_snapshot_coverage_audit_report,
    )

    cal = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(cal, open_days=["20260828"])
    quarterly = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "fina_indicator" / "quarterly"
    quarterly.mkdir(parents=True, exist_ok=True)
    (quarterly / "20260331_fina_indicator.csv").write_text(
        "symbol,ann_date,end_date\n600519.SH,20260408,20260331\n",
        encoding="utf-8",
    )
    (quarterly / "20230331_fina_indicator.csv").write_text(
        "symbol,ann_date,end_date\n" + "\n".join(
            f"{i:06d}.SZ,20230408,20230331" for i in range(1, 11)
        ) + "\n",
        encoding="utf-8",
    )

    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260828",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=cal,
    )

    report = payload["period_based"]["fina_indicator"]
    assert report["expected_period"] == "20260331"
    assert report["expected_record_count"] == 1
    assert report["status"] == "partial"


def test_raw_snapshot_coverage_period_snapshot_uses_last_disclosed_quarter_before_next_deadline(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        generate_raw_snapshot_coverage_audit_report,
    )

    cal = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(cal, open_days=["20260801"])
    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260801",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=cal,
    )

    report = payload["period_based"]["fina_indicator"]
    assert report["expected_period"] == "20260331"
    assert report["status"] == "missing"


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
    assert "raw_breadth_research_window_gaps" in readiness["blockers"]
    assert "sector_global_snapshots_missing" in readiness["blockers"]
    assert "sector_research_window_gaps" in readiness["blockers"]
    assert sector_global["status"] == "missing"
    assert readiness["research_window_calendar_days"] == 80
    assert readiness["formal_serving_or_trading_gate"] is False
    assert readiness["no_training_or_trading_behavior_change"] is True


def test_raw_snapshot_latest_write_does_not_move_to_an_older_as_of_day(tmp_path: Path) -> None:
    import json

    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DatasetSpec,
        generate_raw_snapshot_coverage_audit_report,
    )

    cal = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(cal, open_days=["20260102", "20260103"])
    out_last = tmp_path / "runtime_data" / "raw_snapshot_coverage_last.json"
    datasets = [
        DatasetSpec(
            key="stock_daily_snapshot",
            rel_dir="trad_data/unified/raw/stock/stock_daily/daily",
            filename_regex=r"^(\d{8})_stock_daily\.csv$",
            required_each_open_day=True,
            note="required",
        )
    ]

    latest = generate_raw_snapshot_coverage_audit_report(
        end_day="20260103",
        lookback_years=0.1,
        write=True,
        root_dir=tmp_path,
        calendar_ssot=cal,
        out_last=out_last,
        datasets=datasets,
    )
    older = generate_raw_snapshot_coverage_audit_report(
        end_day="20260102",
        lookback_years=0.1,
        write=True,
        root_dir=tmp_path,
        calendar_ssot=cal,
        out_last=out_last,
        datasets=datasets,
    )

    persisted = json.loads(out_last.read_text(encoding="utf-8"))
    assert latest["publication_status"] == "written"
    assert older["inputs"]["end_day"] == "20260102"
    assert older["publication_status"] == "skipped_older_as_of"
    assert persisted["inputs"]["end_day"] == "20260103"


def test_narrow_operational_dataset_can_use_full_readiness_specs(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DATASETS_DEFAULT,
        DatasetSpec,
        generate_raw_snapshot_coverage_audit_report,
    )

    cal = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(cal, open_days=["20260101"])
    required = DatasetSpec(
        key="stk_limit_snapshot",
        rel_dir="trad_data/unified/raw/stock/stk_limit/daily",
        filename_regex=r"^(\d{8})$",
        required_each_open_day=True,
        note="required",
    )
    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260101",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=cal,
        datasets=[required],
        readiness_dataset_specs=list(DATASETS_DEFAULT),
    )

    readiness = payload["rl_raw_env_facts_readiness"]
    assert readiness["status"] == "blocked"
    assert "sector_global_snapshots_missing" in readiness["blockers"]
    assert payload["datasets"][0]["key"] == "stk_limit_snapshot"


def test_raw_env_readiness_does_not_block_on_gaps_before_rl_research_window(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        DatasetSpec,
        generate_raw_snapshot_coverage_audit_report,
    )

    cal = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(cal, open_days=["20250102", "20260101", "20260102", "20260103"])
    stock_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    stock_dir.mkdir(parents=True, exist_ok=True)
    for day in ("20260101", "20260102", "20260103"):
        (stock_dir / f"{day}_stock_daily.csv").write_text("x\n", encoding="utf-8")
    breadth_dir = tmp_path / "runtime_data" / "market_breadth_daily_history"
    breadth_dir.mkdir(parents=True, exist_ok=True)
    for day in ("20260101", "20260102", "20260103"):
        dashed = f"{day[:4]}-{day[4:6]}-{day[6:]}"
        (breadth_dir / f"{dashed}_demo_market_breadth_daily.json").write_text("{}", encoding="utf-8")
        for name in ("ths_index", "ths_member"):
            root = tmp_path / "trad_data" / "unified" / "raw" / "sector" / name
            root.mkdir(parents=True, exist_ok=True)
            content = "ts_code\n885001.TI\n" if name == "ths_index" else "x\n"
            (root / f"{name}_20260101.csv").write_text(content, encoding="utf-8")

    sector_specs = [
        DatasetSpec(
            key=key,
            rel_dir=f"trad_data/unified/raw/sector/{rel_dir}/daily",
            filename_regex=regex,
            required_each_open_day=True,
            note="sector",
        )
        for key, rel_dir, regex in (
            ("ths_daily_snapshot", "ths_daily", r"^(\d{8})_ths_daily\.csv$"),
            (
                "ths_industry_moneyflow_snapshot",
                "moneyflow_ind_ths",
                r"^(\d{8})_moneyflow_ind_ths\.csv$",
            ),
            (
                "ths_concept_moneyflow_snapshot",
                "moneyflow_cnt_ths",
                r"^(\d{8})_moneyflow_cnt_ths\.csv$",
            ),
        )
    ]
    for spec in sector_specs:
        root = tmp_path / spec.rel_dir
        root.mkdir(parents=True, exist_ok=True)
        suffix = {
            "ths_daily_snapshot": "ths_daily",
            "ths_industry_moneyflow_snapshot": "moneyflow_ind_ths",
            "ths_concept_moneyflow_snapshot": "moneyflow_cnt_ths",
        }[spec.key]
        for day in ("20260101", "20260102", "20260103"):
            content = "ts_code\n885001.TI\n" if spec.key == "ths_daily_snapshot" else "x\n"
            (root / f"{day}_{suffix}.csv").write_text(content, encoding="utf-8")

    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260103",
        lookback_years=2,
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
        ]
        + sector_specs,
    )

    readiness = payload["rl_raw_env_facts_readiness"]
    assert payload["market_breadth_history"]["status"] == "sparse"
    assert readiness["status"] == "ready"
    assert readiness["raw_breadth_research_window_missing_open_days"] == []
    assert readiness["historical_limitations"] == [
        "market_breadth_gaps_before_research_window",
        "sector_history_gaps_before_research_window",
    ]


def test_sector_global_snapshot_uses_latest_version_at_or_before_as_of(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        generate_raw_snapshot_coverage_audit_report,
    )

    calendar = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(calendar, open_days=["20260828"])
    for name in ("ths_index", "ths_member"):
        root = tmp_path / "trad_data" / "unified" / "raw" / "sector" / name
        root.mkdir(parents=True, exist_ok=True)
        (root / f"{name}_20260823.csv").write_text("x\n", encoding="utf-8")
        (root / f"{name}_20260830.csv").write_text("future\n", encoding="utf-8")

    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260828",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=calendar,
    )

    item = payload["sector_global_snapshots"]["items"]["ths_index"]
    assert item["latest_version_day"] == "20260823"
    assert item["latest_available_version_day"] == "20260830"
    assert item["future_version_days"] == ["20260830"]
    assert item["status"] == "ready"
    assert item["lag_days_vs_end_day"] == 5


def test_sector_global_snapshot_reports_future_only_without_as_of_version(tmp_path: Path) -> None:
    from zservices.preflight.raw_snapshot_coverage_audit_service import (
        generate_raw_snapshot_coverage_audit_report,
    )

    calendar = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    _write_calendar(calendar, open_days=["20260828"])
    for name in ("ths_index", "ths_member"):
        root = tmp_path / "trad_data" / "unified" / "raw" / "sector" / name
        root.mkdir(parents=True, exist_ok=True)
        (root / f"{name}_20260830.csv").write_text("future\n", encoding="utf-8")

    payload = generate_raw_snapshot_coverage_audit_report(
        end_day="20260828",
        lookback_years=0.1,
        write=False,
        root_dir=tmp_path,
        calendar_ssot=calendar,
    )

    item = payload["sector_global_snapshots"]["items"]["ths_index"]
    assert item["latest_version_day"] is None
    assert item["latest_available_version_day"] == "20260830"
    assert item["status"] == "future_only"
    assert "ths_index" in payload["sector_global_snapshots"]["missing"]
