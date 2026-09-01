"""
文件路径：tests/unit/zservices/market_env/test_market_breadth_service.py
文件名：test_market_breadth_service.py
文件职责：验证市场涨跌家数广度 facts-only 产物字段、路径和不影响正式交易链的边界。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.market_env.market_breadth_service import (
    CONSUMERS_FORBIDDEN_S1,
    MARKET_BREADTH_DAILY_SCHEMA_VERSION,
    MarketBreadthConfig,
    generate_market_breadth_daily_report,
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def _write_stock_daily(path: Path, rows: list[tuple[str, float | str]]) -> None:
    lines = ["trade_date,symbol,pct_chg,close"]
    for symbol, pct_chg in rows:
        lines.append(f"2026-04-30,{symbol},{pct_chg},10.0")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_generate_market_breadth_daily_report_writes_facts_only_artifacts(tmp_path: Path) -> None:
    stock_dir = tmp_path / "stock_daily"
    stock_dir.mkdir()
    _write_stock_daily(stock_dir / "20260428_stock_daily.csv", [("000001.SZ", 1.0), ("000002.SZ", -1.0)])
    _write_stock_daily(stock_dir / "20260429_stock_daily.csv", [("000001.SZ", 2.0), ("000002.SZ", 0.0)])
    _write_stock_daily(
        stock_dir / "20260430_stock_daily.csv",
        [("000001.SZ", 1.0), ("000002.SZ", -2.0), ("000003.SZ", 0.0), ("000004.SZ", "bad")],
    )
    output_root = tmp_path / "runtime_data"

    payload = generate_market_breadth_daily_report(
        stock_daily_dir=stock_dir,
        output_root=output_root,
        write=True,
        config=MarketBreadthConfig(min_valid_symbols=1),
    )

    assert payload["status"] == "ready"
    assert payload["schema_version"] == MARKET_BREADTH_DAILY_SCHEMA_VERSION
    assert payload["source_trade_date"] == "2026-04-30"
    assert payload["symbol_count"] == 3
    assert payload["up_count"] == 1
    assert payload["down_count"] == 1
    assert payload["flat_count"] == 1
    assert payload["invalid_pct_chg_count"] == 1
    assert payload["breadth"] == 1 / 3
    assert payload["down_breadth"] == 1 / 3
    assert payload["net_breadth"] == 0.0
    assert payload["no_behavior_change"] is True
    consumers_forbidden = _require_texts(payload["consumers_forbidden"])
    assert "orders" in consumers_forbidden
    assert "rl_observation" in consumers_forbidden
    assert set(CONSUMERS_FORBIDDEN_S1).issuperset({"stock_selector_registry", "positions"})

    last_path = output_root / "market_breadth_daily_last.json"
    assert last_path.exists()
    last_payload = json.loads(last_path.read_text(encoding="utf-8"))
    assert last_payload["schema_version"] == MARKET_BREADTH_DAILY_SCHEMA_VERSION
    assert len(list((output_root / "market_breadth_daily_history").glob("*_market_breadth_daily.json"))) == 1


def test_generate_market_breadth_daily_report_builds_three_source_crosscheck(tmp_path: Path) -> None:
    stock_dir = tmp_path / "stock_daily"
    stock_dir.mkdir()
    _write_stock_daily(
        stock_dir / "20260430_stock_daily.csv",
        [("000001.SZ", -1.0), ("000002.SZ", -2.0), ("000003.SZ", 1.0), ("000004.SZ", -0.5)],
    )
    sector_dir = tmp_path / "sector_daily"
    sector_dir.mkdir()
    (sector_dir / "20260430_ths_daily.csv").write_text(
        "ts_code,trade_date,pct_change\n"
        "885001.TI,20260430,-1.0\n"
        "885002.TI,20260430,-2.0\n"
        "885003.TI,20260430,0.5\n",
        encoding="utf-8",
    )
    facts_path = tmp_path / "market_env_daily_facts__000001.SH__demo.csv"
    facts_path.write_text(
        "trade_date,market_trend_direction\n"
        "2026-04-29,sideways\n"
        "2026-04-30,upward\n",
        encoding="utf-8",
    )
    pointer_path = tmp_path / "market_env_daily_facts_last.json"
    pointer_path.write_text(
        json.dumps(
            {
                "status": "ready",
                "files_by_index_symbol": {
                    "000001.SH": {
                        "path": str(facts_path),
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    payload = generate_market_breadth_daily_report(
        stock_daily_dir=stock_dir,
        sector_daily_dir=sector_dir,
        market_env_daily_facts_pointer=pointer_path,
        output_root=tmp_path / "runtime_data",
        write=False,
        config=MarketBreadthConfig(min_valid_symbols=1),
    )

    crosscheck = _require_object(payload["market_state_crosscheck"])
    assert crosscheck["status"] == "ready"
    assert crosscheck["signal"] == "RED"
    assert crosscheck["index_direction"] == "up"
    assert crosscheck["sector_direction"] == "down"
    assert crosscheck["stock_direction"] == "down"
    assert crosscheck["no_behavior_change"] is True


def test_generate_market_breadth_daily_report_error_does_not_overwrite_latest(tmp_path: Path) -> None:
    output_root = tmp_path / "runtime_data"
    output_root.mkdir()
    last_path = output_root / "market_breadth_daily_last.json"
    last_path.write_text('{"status":"ready","sentinel":true}\n', encoding="utf-8")

    payload = generate_market_breadth_daily_report(
        stock_daily_dir=tmp_path / "missing",
        output_root=output_root,
        write=True,
    )

    assert payload["status"] == "error"
    assert payload["reason"] == "stock_daily_snapshot_missing"
    assert json.loads(last_path.read_text(encoding="utf-8"))["sentinel"] is True


def test_generate_market_breadth_daily_report_history_only_does_not_publish_last(tmp_path: Path) -> None:
    stock_dir = tmp_path / "stock_daily"
    stock_dir.mkdir()
    _write_stock_daily(
        stock_dir / "20260430_stock_daily.csv",
        [("000001.SZ", 1.0), ("000002.SZ", -1.0)],
    )
    output_root = tmp_path / "runtime_data"
    last_path = output_root / "market_breadth_daily_last.json"
    output_root.mkdir()
    last_path.write_text('{"sentinel":true}\n', encoding="utf-8")

    payload = generate_market_breadth_daily_report(
        stock_daily_dir=stock_dir,
        output_root=output_root,
        write=True,
        publish_last=False,
        config=MarketBreadthConfig(min_valid_symbols=1),
    )

    artifacts = _require_object(payload["artifacts"])
    assert artifacts["last_published"] is False
    assert artifacts["last_path"] is None
    assert json.loads(last_path.read_text(encoding="utf-8"))["sentinel"] is True
    assert len(list((output_root / "market_breadth_daily_history").glob("*_market_breadth_daily.json"))) == 1


def test_generate_market_breadth_daily_report_does_not_regress_latest_pointer(tmp_path: Path) -> None:
    stock_dir = tmp_path / "stock_daily"
    stock_dir.mkdir()
    _write_stock_daily(
        stock_dir / "20260430_stock_daily.csv",
        [("000001.SZ", 1.0), ("000002.SZ", -1.0)],
    )
    output_root = tmp_path / "runtime_data"
    output_root.mkdir()
    last_path = output_root / "market_breadth_daily_last.json"
    last_path.write_text(
        json.dumps({"as_of_date": "2026-05-01", "source_trade_date": "2026-05-01", "sentinel": True}),
        encoding="utf-8",
    )

    payload = generate_market_breadth_daily_report(
        as_of_date="2026-04-30",
        stock_daily_dir=stock_dir,
        output_root=output_root,
        write=True,
        publish_last=True,
        config=MarketBreadthConfig(min_valid_symbols=1),
    )

    artifacts = _require_object(payload["artifacts"])
    assert artifacts["last_published"] is False
    assert artifacts["last_path"] is None
    assert artifacts["last_publish_skip_reason"] == "latest_pointer_regression"
    assert json.loads(last_path.read_text(encoding="utf-8"))["sentinel"] is True
    assert len(list((output_root / "market_breadth_daily_history").glob("*_market_breadth_daily.json"))) == 1


def test_generate_market_breadth_daily_report_publishes_newer_latest_pointer(tmp_path: Path) -> None:
    stock_dir = tmp_path / "stock_daily"
    stock_dir.mkdir()
    _write_stock_daily(
        stock_dir / "20260430_stock_daily.csv",
        [("000001.SZ", 1.0), ("000002.SZ", -1.0)],
    )
    output_root = tmp_path / "runtime_data"
    output_root.mkdir()
    last_path = output_root / "market_breadth_daily_last.json"
    last_path.write_text(
        json.dumps({"as_of_date": "2026-04-29", "source_trade_date": "2026-04-29", "sentinel": True}),
        encoding="utf-8",
    )

    payload = generate_market_breadth_daily_report(
        as_of_date="2026-04-30",
        stock_daily_dir=stock_dir,
        output_root=output_root,
        write=True,
        publish_last=True,
        config=MarketBreadthConfig(min_valid_symbols=1),
    )

    artifacts = _require_object(payload["artifacts"])
    assert artifacts["last_published"] is True
    assert artifacts["last_publish_skip_reason"] is None
    assert json.loads(last_path.read_text(encoding="utf-8"))["source_trade_date"] == "2026-04-30"


def test_generate_market_breadth_daily_report_refreshes_same_day_latest_pointer(tmp_path: Path) -> None:
    stock_dir = tmp_path / "stock_daily"
    stock_dir.mkdir()
    _write_stock_daily(
        stock_dir / "20260430_stock_daily.csv",
        [("000001.SZ", 1.0), ("000002.SZ", -1.0)],
    )
    output_root = tmp_path / "runtime_data"
    output_root.mkdir()
    last_path = output_root / "market_breadth_daily_last.json"
    last_path.write_text(
        json.dumps({"as_of_date": "2026-04-30", "source_trade_date": "2026-04-30", "sentinel": True}),
        encoding="utf-8",
    )

    payload = generate_market_breadth_daily_report(
        as_of_date="2026-04-30",
        stock_daily_dir=stock_dir,
        output_root=output_root,
        write=True,
        publish_last=True,
        config=MarketBreadthConfig(min_valid_symbols=1),
    )

    artifacts = _require_object(payload["artifacts"])
    assert artifacts["last_published"] is True
    assert artifacts["last_publish_skip_reason"] is None
    refreshed = json.loads(last_path.read_text(encoding="utf-8"))
    assert refreshed["source_trade_date"] == "2026-04-30"
    assert "sentinel" not in refreshed
