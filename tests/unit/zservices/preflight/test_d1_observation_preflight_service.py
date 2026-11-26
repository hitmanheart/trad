"""
文件路径：tests/unit/zservices/preflight/test_d1_observation_preflight_service.py
文件职责：
- 单测：D1 observation preflight 能选出 latest_complete_trade_date；
- 单测：若 cyq_perf 或已知板块类型冲突，必须 fail-closed blocked；
- 单测：周中新增板块尚未进入周度主表时，不得拖旧全市场交易日。
"""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pandas as pd
import pytest


def _write_csv(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8")


def _as_dict(value: Any) -> dict[Any, Any]:
    return value if isinstance(value, dict) else {}


@pytest.fixture(autouse=True)
def _restore_d1_preflight_local_udm_provider() -> Generator[None, None, None]:
    import zinfra.persistence.unified_data_manager as udm_mod
    import zservices.preflight.d1_observation_preflight_service as svc

    svc.get_local_unified_data_manager = udm_mod.get_local_unified_data_manager
    yield
    svc.get_local_unified_data_manager = udm_mod.get_local_unified_data_manager


def test_d1_observation_preflight_selects_latest_complete_trade_date(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.d1_observation_preflight_service import run_d1_observation_preflight

    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    _write_csv(raw_root / "fund/moneyflow/20260227_moneyflow.csv", pd.DataFrame([{"trade_date": "20260227"}]))
    _write_csv(raw_root / "fund/moneyflow/20260228_moneyflow.csv", pd.DataFrame([{"trade_date": "20260228"}]))
    _write_csv(raw_root / "sector/ths_daily/daily/20260227_ths_daily.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/ths_daily/daily/20260228_ths_daily.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_ind_ths/daily/20260227_moneyflow_ind_ths.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_ind_ths/daily/20260228_moneyflow_ind_ths.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_cnt_ths/daily/20260227_moneyflow_cnt_ths.csv", pd.DataFrame([{"ts_code": "885002.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_cnt_ths/daily/20260228_moneyflow_cnt_ths.csv", pd.DataFrame([{"ts_code": "885002.TI"}]))
    _write_csv(
        raw_root / "sector/ths_index/ths_index_20260228.csv",
        pd.DataFrame(
            [
                {"ts_code": "885001.TI", "type": "I"},
                {"ts_code": "885002.TI", "type": "N"},
            ]
        ),
    )
    _write_csv(
        raw_root / "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv",
        pd.DataFrame(
            [
                {"ts_code": "000001.SZ", "trade_date": "20260227", "winner_rate": 0.5, "cost_15pct": 9.0, "cost_50pct": 10.0, "cost_85pct": 11.0},
                {"ts_code": "000001.SZ", "trade_date": "20260228", "winner_rate": 0.6, "cost_15pct": 9.1, "cost_50pct": 10.1, "cost_85pct": 11.1},
            ]
        ),
    )

    out = run_d1_observation_preflight(symbols=["000001.SZ"], as_of_date="20260228", write_report=False)
    assert str(out.get("status") or "") == "success"
    assert str(out.get("latest_complete_trade_date") or "") == "20260228"


def test_latest_date_based_complete_trade_date_uses_common_source_date(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.d1_observation_preflight_service import (
        resolve_latest_date_based_complete_trade_date,
    )

    raw_root = PathManager().get_data_dir("raw")
    source_files = [
        "fund/moneyflow/20261029_moneyflow.csv",
        "fund/moneyflow/20261030_moneyflow.csv",
        "sector/ths_daily/daily/20261029_ths_daily.csv",
        "sector/ths_daily/daily/20261030_ths_daily.csv",
        "sector/moneyflow_ind_ths/daily/20261029_moneyflow_ind_ths.csv",
        "sector/moneyflow_ind_ths/daily/20261030_moneyflow_ind_ths.csv",
        "sector/moneyflow_cnt_ths/daily/20261029_moneyflow_cnt_ths.csv",
    ]
    for relative_path in source_files:
        _write_csv(raw_root / relative_path, pd.DataFrame([{"trade_date": "20261029"}]))

    assert resolve_latest_date_based_complete_trade_date() == "20261029"


def test_d1_observation_preflight_blocks_on_middle_gap_in_actual_training_window(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.d1_observation_preflight_service import run_d1_observation_preflight

    raw_root = PathManager().get_data_dir("raw")
    for day in ("20260227", "20260228"):
        _write_csv(
            raw_root / f"fund/moneyflow/{day}_moneyflow.csv",
            pd.DataFrame([{"trade_date": day}]),
        )
        _write_csv(
            raw_root / f"sector/ths_daily/daily/{day}_ths_daily.csv",
            pd.DataFrame([{"ts_code": "885001.TI"}]),
        )
        _write_csv(
            raw_root / f"sector/moneyflow_cnt_ths/daily/{day}_moneyflow_cnt_ths.csv",
            pd.DataFrame([{"ts_code": "885002.TI"}]),
        )
    _write_csv(
        raw_root / "sector/moneyflow_ind_ths/daily/20260228_moneyflow_ind_ths.csv",
        pd.DataFrame([{"ts_code": "885001.TI"}]),
    )

    out = run_d1_observation_preflight(
        symbols=["000001.SZ"],
        as_of_date="20260228",
        required_trade_dates=["20260227", "20260228"],
        write_report=False,
    )

    assert out["status"] == "blocked"
    assert out["reason"] == "date_based_sources_incomplete_in_required_window"
    missing = _as_dict(out["date_based_source_missing_required_dates"])
    assert missing["moneyflow_ind_ths"] == ["20260227"]
    repair = _as_dict(_as_dict(out["auto_repair_hints"])["required_open_day_repair"])
    assert repair["target_trade_dates"] == ["20260227"]


def test_d1_observation_preflight_blocks_cyq_middle_gap_in_actual_training_window(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.d1_observation_preflight_service import run_d1_observation_preflight

    raw_root = PathManager().get_data_dir("raw")
    for day in ("20260227", "20260228", "20260302"):
        _write_csv(raw_root / f"fund/moneyflow/{day}_moneyflow.csv", pd.DataFrame([{"trade_date": day}]))
        _write_csv(raw_root / f"sector/ths_daily/daily/{day}_ths_daily.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
        _write_csv(raw_root / f"sector/moneyflow_ind_ths/daily/{day}_moneyflow_ind_ths.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
        _write_csv(raw_root / f"sector/moneyflow_cnt_ths/daily/{day}_moneyflow_cnt_ths.csv", pd.DataFrame([{"ts_code": "885002.TI"}]))
    _write_csv(
        raw_root / "sector/ths_index/ths_index_20260228.csv",
        pd.DataFrame([{"ts_code": "885001.TI", "type": "I"}, {"ts_code": "885002.TI", "type": "N"}]),
    )
    _write_csv(
        raw_root / "stock/stock_daily/symbol/000001.SZ_stock_daily.csv",
        pd.DataFrame([
            {"trade_date": "2026-02-27", "symbol": "000001.SZ", "open": 10, "high": 10, "low": 10, "close": 10, "volume": 1},
            {"trade_date": "2026-02-28", "symbol": "000001.SZ", "open": 10, "high": 10, "low": 10, "close": 10, "volume": 1},
            {"trade_date": "2026-03-02", "symbol": "000001.SZ", "open": 10, "high": 10, "low": 10, "close": 10, "volume": 1},
        ]),
    )
    _write_csv(
        raw_root / "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv",
        pd.DataFrame([
            {"ts_code": "000001.SZ", "trade_date": "20260227", "winner_rate": 0.5, "cost_15pct": 9.0, "cost_50pct": 10.0, "cost_85pct": 11.0},
            {"ts_code": "000001.SZ", "trade_date": "20260302", "winner_rate": 0.6, "cost_15pct": 9.1, "cost_50pct": 10.1, "cost_85pct": 11.1},
        ]),
    )

    out = run_d1_observation_preflight(
        symbols=["000001.SZ"],
        as_of_date="20260302",
        required_trade_dates=["20260227", "20260228", "20260302"],
        write_report=False,
    )

    assert out["status"] == "blocked"
    assert out["reason"] == "cyq_perf_not_aligned"
    missing = _as_dict(out.get("cyq_missing_trade_dates_by_symbol"))
    assert missing["000001.SZ"] == ["20260228"]
    hints = _as_dict(out.get("auto_repair_hints"))
    assert _as_dict(hints.get("cyq_history_bootstrap")) == {
        "eligible": False, "symbols_count": 0, "symbols_sample": [],
    }
    assert _as_dict(hints.get("manual_investigation")) == {
        "required": True, "reasons": ["cyq_trade_date_alignment_gap"],
    }
    assert run_d1_observation_preflight(
        symbols=["000001.SZ"], as_of_date="20260302",
        required_trade_dates=["20260227", "20260228", "20260302"], write_report=False,
    ) == out

    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_signals_snapshot import (
        _summarize_training_evidence,
    )

    manifest_path = tmp_path / "training_manifest.json"
    manifest_path.write_text(
        json.dumps({"status": "failed", "metadata": {"observation_preflight": out}}), encoding="utf-8",
    )
    evidence = _summarize_training_evidence(
        symbol="000001.SZ", training_run_id=None,
        training_manifest_path=str(manifest_path), cache={},
    )
    assert evidence is not None
    assert evidence["observation_preflight_status"] == "blocked"
    assert evidence["observation_auto_repair_cyq_history_bootstrap_eligible"] is False
    assert evidence["observation_auto_repair_cyq_history_bootstrap_symbols_count"] == 0
    assert evidence["observation_auto_repair_manual_investigation_required"] is True
    assert evidence["observation_auto_repair_manual_investigation_reasons"] == ["cyq_trade_date_alignment_gap"]


def test_d1_observation_preflight_blocks_when_cyq_missing_for_symbol(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.d1_observation_preflight_service import run_d1_observation_preflight

    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    _write_csv(raw_root / "fund/moneyflow/20260228_moneyflow.csv", pd.DataFrame([{"trade_date": "20260228"}]))
    _write_csv(raw_root / "sector/ths_daily/daily/20260228_ths_daily.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_ind_ths/daily/20260228_moneyflow_ind_ths.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_cnt_ths/daily/20260228_moneyflow_cnt_ths.csv", pd.DataFrame([{"ts_code": "885002.TI"}]))
    _write_csv(
        raw_root / "stock/stock_daily/symbol/000001.SZ_stock_daily.csv",
        pd.DataFrame(
            [
                {"trade_date": "2026-02-28", "symbol": "000001.SZ", "open": 10, "high": 10, "low": 10, "close": 10, "pct_chg": 0, "volume": 1, "amount": 1},
            ]
        ),
    )
    _write_csv(
        raw_root / "sector/ths_index/ths_index_20260228.csv",
        pd.DataFrame(
            [
                {"ts_code": "885001.TI", "type": "I"},
                {"ts_code": "885002.TI", "type": "N"},
            ]
        ),
    )

    out = run_d1_observation_preflight(symbols=["000001.SZ"], as_of_date="20260228", write_report=False)
    assert str(out.get("status") or "") == "blocked"
    assert str(out.get("reason") or "") == "cyq_perf_not_aligned"
    hints = _as_dict(out.get("auto_repair_hints"))
    cyq_hint = _as_dict(hints.get("cyq_history_bootstrap"))
    assert bool(cyq_hint.get("eligible")) is True
    assert int(cyq_hint.get("symbols_count") or 0) == 1
    assert list(cyq_hint.get("symbols_sample") or []) == ["000001.SZ"]


def test_d1_observation_preflight_ignores_invalid_concept_sector_rows(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.d1_observation_preflight_service import run_d1_observation_preflight

    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    _write_csv(raw_root / "fund/moneyflow/20260228_moneyflow.csv", pd.DataFrame([{"trade_date": "20260228"}]))
    _write_csv(raw_root / "sector/ths_daily/daily/20260228_ths_daily.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_ind_ths/daily/20260228_moneyflow_ind_ths.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(
        raw_root / "sector/moneyflow_cnt_ths/daily/20260228_moneyflow_cnt_ths.csv",
        pd.DataFrame(
            [
                {"ts_code": "885002.TI"},
                {"ts_code": None, "name": "bad-row-should-ignore"},
            ]
        ),
    )
    _write_csv(
        raw_root / "sector/ths_index/ths_index_20260228.csv",
        pd.DataFrame(
            [
                {"ts_code": "885001.TI", "type": "I"},
                {"ts_code": "885002.TI", "type": "N"},
            ]
        ),
    )
    _write_csv(
        raw_root / "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv",
        pd.DataFrame(
            [
                {"ts_code": "000001.SZ", "trade_date": "20260228", "winner_rate": 0.6, "cost_15pct": 9.1, "cost_50pct": 10.1, "cost_85pct": 11.1},
            ]
        ),
    )

    out = run_d1_observation_preflight(symbols=["000001.SZ"], as_of_date="20260228", write_report=False)

    assert str(out.get("status") or "") == "success"
    assert str(out.get("latest_complete_trade_date") or "") == "20260228"
    sector_mapping = _as_dict(out.get("sector_mapping"))
    assert str(sector_mapping.get("status") or "") == "success"
    assert list(sector_mapping.get("missing_sector_codes_sample") or []) == []
    assert int(sector_mapping.get("concept_ignored_invalid_ts_code_count") or 0) == 1
    assert list(sector_mapping.get("concept_ignored_invalid_ts_code_sample") or []) == ["nan"]


def test_d1_observation_preflight_allows_new_sector_missing_from_weekly_index_snapshot(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.d1_observation_preflight_service import run_d1_observation_preflight

    raw_root = PathManager().get_data_dir("raw")
    _write_csv(raw_root / "fund/moneyflow/20260228_moneyflow.csv", pd.DataFrame([{"trade_date": "20260228"}]))
    _write_csv(raw_root / "sector/ths_daily/daily/20260228_ths_daily.csv", pd.DataFrame([{"ts_code": "886112.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_ind_ths/daily/20260228_moneyflow_ind_ths.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_cnt_ths/daily/20260228_moneyflow_cnt_ths.csv", pd.DataFrame([{"ts_code": "886112.TI"}]))
    _write_csv(
        raw_root / "sector/ths_index/ths_index_20260225.csv",
        pd.DataFrame([{"ts_code": "885001.TI", "type": "I"}]),
    )
    _write_csv(
        raw_root / "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv",
        pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "trade_date": "20260228",
                    "winner_rate": 0.6,
                    "cost_15pct": 9.1,
                    "cost_50pct": 10.1,
                    "cost_85pct": 11.1,
                }
            ]
        ),
    )

    out = run_d1_observation_preflight(symbols=["000001.SZ"], as_of_date="20260228", write_report=False)

    assert str(out.get("status") or "") == "success"
    assert str(out.get("latest_complete_trade_date") or "") == "20260228"
    assert str(_as_dict(out.get("sector_mapping")).get("status") or "") == "success"


def test_d1_observation_preflight_blocks_known_sector_type_conflict(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.d1_observation_preflight_service import run_d1_observation_preflight

    raw_root = PathManager().get_data_dir("raw")
    _write_csv(raw_root / "fund/moneyflow/20260228_moneyflow.csv", pd.DataFrame([{"trade_date": "20260228"}]))
    _write_csv(raw_root / "sector/ths_daily/daily/20260228_ths_daily.csv", pd.DataFrame([{"ts_code": "885002.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_ind_ths/daily/20260228_moneyflow_ind_ths.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_cnt_ths/daily/20260228_moneyflow_cnt_ths.csv", pd.DataFrame([{"ts_code": "885002.TI"}]))
    _write_csv(
        raw_root / "sector/ths_index/ths_index_20260228.csv",
        pd.DataFrame(
            [
                {"ts_code": "885001.TI", "type": "I"},
                {"ts_code": "885002.TI", "type": "I"},
            ]
        ),
    )
    _write_csv(
        raw_root / "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv",
        pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "trade_date": "20260228",
                    "winner_rate": 0.6,
                    "cost_15pct": 9.1,
                    "cost_50pct": 10.1,
                    "cost_85pct": 11.1,
                }
            ]
        ),
    )

    out = run_d1_observation_preflight(symbols=["000001.SZ"], as_of_date="20260228", write_report=False)

    assert str(out.get("status") or "") == "blocked"
    assert str(out.get("reason") or "") == "sector_type_mapping_failed"
    assert list(_as_dict(out.get("sector_mapping")).get("missing_sector_codes_sample") or []) == ["885002.TI"]


def test_d1_observation_preflight_falls_back_to_latest_cyq_aligned_trade_date(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.d1_observation_preflight_service import run_d1_observation_preflight

    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    _write_csv(raw_root / "fund/moneyflow/20260227_moneyflow.csv", pd.DataFrame([{"trade_date": "20260227"}]))
    _write_csv(raw_root / "fund/moneyflow/20260228_moneyflow.csv", pd.DataFrame([{"trade_date": "20260228"}]))
    _write_csv(raw_root / "sector/ths_daily/daily/20260227_ths_daily.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/ths_daily/daily/20260228_ths_daily.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_ind_ths/daily/20260227_moneyflow_ind_ths.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_ind_ths/daily/20260228_moneyflow_ind_ths.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_cnt_ths/daily/20260227_moneyflow_cnt_ths.csv", pd.DataFrame([{"ts_code": "885002.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_cnt_ths/daily/20260228_moneyflow_cnt_ths.csv", pd.DataFrame([{"ts_code": "885002.TI"}]))
    _write_csv(
        raw_root / "stock/stock_daily/symbol/000001.SZ_stock_daily.csv",
        pd.DataFrame(
            [
                {"trade_date": "2026-02-27", "symbol": "000001.SZ", "open": 10, "high": 10, "low": 10, "close": 10, "pct_chg": 0, "volume": 1, "amount": 1},
                {"trade_date": "2026-02-28", "symbol": "000001.SZ", "open": 11, "high": 11, "low": 11, "close": 11, "pct_chg": 0, "volume": 1, "amount": 1},
            ]
        ),
    )
    _write_csv(
        raw_root / "sector/ths_index/ths_index_20260228.csv",
        pd.DataFrame(
            [
                {"ts_code": "885001.TI", "type": "I"},
                {"ts_code": "885002.TI", "type": "N"},
            ]
        ),
    )
    _write_csv(
        raw_root / "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv",
        pd.DataFrame(
            [
                {"ts_code": "000001.SZ", "trade_date": "20260227", "winner_rate": 0.5, "cost_15pct": 9.0, "cost_50pct": 10.0, "cost_85pct": 11.0},
            ]
        ),
    )

    out = run_d1_observation_preflight(symbols=["000001.SZ"], as_of_date="20260228", write_report=False)
    assert str(out.get("status") or "") == "success"
    assert str(out.get("latest_date_based_complete_trade_date") or "") == "20260228"
    assert str(out.get("latest_complete_trade_date") or "") == "20260227"


def test_d1_observation_preflight_does_not_let_suspended_symbol_drag_global_latest_complete_trade_date(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.d1_observation_preflight_service import run_d1_observation_preflight

    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    for td in ("20260227", "20260228"):
        _write_csv(raw_root / f"fund/moneyflow/{td}_moneyflow.csv", pd.DataFrame([{"trade_date": td}]))
        _write_csv(raw_root / f"sector/ths_daily/daily/{td}_ths_daily.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
        _write_csv(raw_root / f"sector/moneyflow_ind_ths/daily/{td}_moneyflow_ind_ths.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
        _write_csv(raw_root / f"sector/moneyflow_cnt_ths/daily/{td}_moneyflow_cnt_ths.csv", pd.DataFrame([{"ts_code": "885002.TI"}]))
    _write_csv(
        raw_root / "sector/ths_index/ths_index_20260228.csv",
        pd.DataFrame(
            [
                {"ts_code": "885001.TI", "type": "I"},
                {"ts_code": "885002.TI", "type": "N"},
            ]
        ),
    )
    _write_csv(
        raw_root / "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv",
        pd.DataFrame(
            [
                {"ts_code": "000001.SZ", "trade_date": "20260227", "winner_rate": 0.5, "cost_15pct": 9.0, "cost_50pct": 10.0, "cost_85pct": 11.0},
                {"ts_code": "000001.SZ", "trade_date": "20260228", "winner_rate": 0.6, "cost_15pct": 9.1, "cost_50pct": 10.1, "cost_85pct": 11.1},
            ]
        ),
    )
    _write_csv(
        raw_root / "stock/cyq_perf/symbol/000002.SZ_cyq_perf.csv",
        pd.DataFrame(
            [
                {"ts_code": "000002.SZ", "trade_date": "20260227", "winner_rate": 0.7, "cost_15pct": 10.0, "cost_50pct": 11.0, "cost_85pct": 12.0},
            ]
        ),
    )
    _write_csv(
        raw_root / "stock/stock_daily/symbol/000001.SZ_stock_daily.csv",
        pd.DataFrame(
            [
                {"trade_date": "2026-02-27", "symbol": "000001.SZ", "open": 10, "high": 10, "low": 10, "close": 10, "pct_chg": 0, "volume": 1, "amount": 1},
                {"trade_date": "2026-02-28", "symbol": "000001.SZ", "open": 11, "high": 11, "low": 11, "close": 11, "pct_chg": 0, "volume": 1, "amount": 1},
            ]
        ),
    )
    _write_csv(
        raw_root / "stock/stock_daily/symbol/000002.SZ_stock_daily.csv",
        pd.DataFrame(
            [
                {"trade_date": "2026-02-27", "symbol": "000002.SZ", "open": 20, "high": 20, "low": 20, "close": 20, "pct_chg": 0, "volume": 1, "amount": 1},
            ]
        ),
    )
    _write_csv(
        raw_root / "stock/suspend/daily/20260228_suspend.csv",
        pd.DataFrame([{"symbol": "000002.SZ", "date": "20260228", "suspend_timing": ""}]),
    )

    out = run_d1_observation_preflight(
        symbols=["000001.SZ", "000002.SZ"],
        as_of_date="20260228",
        write_report=False,
    )

    assert str(out.get("status") or "") == "success"
    assert str(out.get("latest_date_based_complete_trade_date") or "") == "20260228"
    assert str(out.get("latest_complete_trade_date") or "") == "20260228"
    assert str(out.get("latest_complete_trade_date_resolution_status") or "") == "exact_date_based_with_suspend_exemption"
    assert int(out.get("cyq_missing_symbols_count") or 0) == 0
    assert int(out.get("cyq_suspend_exempt_symbol_count") or 0) == 1
    assert list(out.get("cyq_suspend_exempt_symbols_sample") or []) == ["000002.SZ"]


def test_d1_observation_preflight_blocks_when_cyq_tradability_context_is_missing(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.d1_observation_preflight_service import run_d1_observation_preflight

    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    _write_csv(raw_root / "fund/moneyflow/20260228_moneyflow.csv", pd.DataFrame([{"trade_date": "20260228"}]))
    _write_csv(raw_root / "sector/ths_daily/daily/20260228_ths_daily.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_ind_ths/daily/20260228_moneyflow_ind_ths.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_cnt_ths/daily/20260228_moneyflow_cnt_ths.csv", pd.DataFrame([{"ts_code": "885002.TI"}]))
    _write_csv(
        raw_root / "sector/ths_index/ths_index_20260228.csv",
        pd.DataFrame(
            [
                {"ts_code": "885001.TI", "type": "I"},
                {"ts_code": "885002.TI", "type": "N"},
            ]
        ),
    )
    _write_csv(
        raw_root / "stock/cyq_perf/symbol/000001.SZ_cyq_perf.csv",
        pd.DataFrame(
            [
                {"ts_code": "000001.SZ", "trade_date": "20260227", "winner_rate": 0.5, "cost_15pct": 9.0, "cost_50pct": 10.0, "cost_85pct": 11.0},
            ]
        ),
    )

    out = run_d1_observation_preflight(symbols=["000001.SZ"], as_of_date="20260228", write_report=False)
    assert str(out.get("status") or "") == "blocked"
    assert str(out.get("reason") or "") == "cyq_tradability_context_missing"
    assert list(out.get("cyq_tradability_context_missing_symbols_sample") or []) == ["000001.SZ"]


def test_d1_observation_preflight_marks_required_open_day_repair_hint_when_date_sources_lag(monkeypatch, tmp_path) -> None:
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.d1_observation_preflight_service import run_d1_observation_preflight

    pm = PathManager()
    raw_root = pm.get_data_dir("raw")
    _write_csv(raw_root / "fund/moneyflow/20260228_moneyflow.csv", pd.DataFrame([{"trade_date": "20260228"}]))
    _write_csv(raw_root / "sector/moneyflow_ind_ths/daily/20260228_moneyflow_ind_ths.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))
    _write_csv(raw_root / "sector/moneyflow_cnt_ths/daily/20260228_moneyflow_cnt_ths.csv", pd.DataFrame([{"ts_code": "885002.TI"}]))
    # ths_daily 故意缺 20260228，只给前一天
    _write_csv(raw_root / "sector/ths_daily/daily/20260227_ths_daily.csv", pd.DataFrame([{"ts_code": "885001.TI"}]))

    out = run_d1_observation_preflight(symbols=["000001.SZ"], as_of_date="20260228", write_report=False)
    assert str(out.get("status") or "") == "blocked"
    assert str(out.get("reason") or "") == "no_latest_complete_trade_date"
    assert "ths_daily" in list(out.get("date_based_sources_missing_as_of") or [])
    hints = _as_dict(out.get("auto_repair_hints"))
    repair = _as_dict(hints.get("required_open_day_repair"))
    assert bool(repair.get("eligible")) is True
    assert "ths_daily_snapshot" in list(repair.get("dataset_keys") or [])
    assert "ths_daily" in list(repair.get("source_names") or [])
