"""文件路径：tests/unit/zservices/market_env/test_market_index_risk_facts_service.py
文件名：test_market_index_risk_facts_service.py
文件职责：验证多指数市场价格风险 facts-only 服务。
"""

from __future__ import annotations

import time
from datetime import date, timedelta
from pathlib import Path

import pytest

from zservices.market_env.market_index_risk_facts_service import (
    _clear_market_index_risk_facts_caches,
    _load_index_daily_rows,
    _load_index_minute_30m_rows,
    build_market_index_risk_facts,
)


def _require_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {str(key): item for key, item in value.items()}


def _require_json_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _write_index_csv(
    root: Path,
    symbol: str,
    closes: list[float],
    *,
    start: date = date(2026, 1, 1),
    amounts: list[float] | None = None,
) -> None:
    root.mkdir(parents=True, exist_ok=True)
    lines = ["symbol,date,close,open,high,low,pre_close,change,pct_chg,volume,amount"]
    for idx, close in enumerate(closes):
        day = start + timedelta(days=idx)
        amount = amounts[idx] if amounts is not None else 1.0
        lines.append(f"{symbol},{day.isoformat()},{close},{close},{close},{close},{close},0,0,1,{amount}")
    (root / f"{symbol}_daily.csv").write_text("\n".join(lines), encoding="utf-8")


def _write_index_minute_30m_csv(
    root: Path,
    symbol: str,
    *,
    trade_date: str = "2026-04-14",
    closes: list[float] | None = None,
) -> None:
    root.mkdir(parents=True, exist_ok=True)
    values = closes or [100.0, 101.0, 102.0, 101.5, 101.0, 100.5, 100.0, 99.5]
    lines = ["ts_code,trade_time,close,open,high,low,vol,amount"]
    for idx, close in enumerate(values):
        slots = ["09:30", "10:00", "10:30", "11:00", "13:00", "13:30", "14:00", "14:30"]
        trade_time = f"{trade_date} {slots[idx]}:00"
        high = close + 1.0
        low = close - 1.0
        lines.append(f"{symbol},{trade_time},{close},{close},{high},{low},1,1000")
    (root / f"{symbol}_minute_30m.csv").write_text("\n".join(lines), encoding="utf-8")


def test_load_index_daily_rows_reuses_cache_without_reopening_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tmp_path / "index" / "daily"
    _clear_market_index_risk_facts_caches()
    _write_index_csv(root, "399006.SZ", [2000.0 + idx * 10.0 for idx in range(80)])

    rows_first, diag_first = _load_index_daily_rows("399006.SZ", index_daily_dir=root)
    target_path = root / "399006.SZ_daily.csv"
    path_cls = type(target_path)
    original_open = path_cls.open

    def _guard_open(
        self: Path,
        mode: str = "r",
        buffering: int = -1,
        encoding: str | None = None,
        errors: str | None = None,
        newline: str | None = None,
    ) -> object:
        if Path(self) == target_path:
            raise AssertionError("daily csv should have been served from cache")
        return original_open(
            self,
            mode=mode,
            buffering=buffering,
            encoding=encoding,
            errors=errors,
            newline=newline,
        )

    monkeypatch.setattr(path_cls, "open", _guard_open)
    rows_second, diag_second = _load_index_daily_rows("399006.SZ", index_daily_dir=root)

    assert rows_first == rows_second
    assert diag_first == diag_second


def test_load_index_daily_rows_filters_bad_duplicate_before_date_deduplication(tmp_path: Path) -> None:
    root = tmp_path / "index" / "daily"
    root.mkdir(parents=True, exist_ok=True)
    (root / "000300.SH_daily.csv").write_text(
        "\n".join(
            [
                "symbol,date,close,open,high,low,volume,amount",
                "000300.SH,2025-01-02,3820.3952,3931.8155,3934.2034,3796.3389,217898724,3000",
                "000300.SH,2025-01-02,3900.0,,3901.0,3899.0,,3000",
            ]
        ),
        encoding="utf-8",
    )
    _clear_market_index_risk_facts_caches()

    rows, diag = _load_index_daily_rows("000300.SH", index_daily_dir=root)

    assert rows == [{"date": "2025-01-02", "close": 3820.3952, "amount": 3000.0}]
    assert diag["invalid_rows"] == 1
    assert diag["duplicate_date_rows"] == 0


def test_load_index_minute_30m_rows_cache_invalidates_after_file_change(tmp_path: Path) -> None:
    root = tmp_path / "index" / "minute_30m"
    _clear_market_index_risk_facts_caches()
    _write_index_minute_30m_csv(root, "000300.SH", closes=[100.0, 99.0, 98.0, 97.0, 96.0, 95.0, 94.0, 93.0])

    rows_first, _ = _load_index_minute_30m_rows("000300.SH", index_minute_30m_dir=root)
    assert rows_first[-1]["close"] == 93.0

    time.sleep(0.01)
    _write_index_minute_30m_csv(root, "000300.SH", closes=[100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0])

    rows_second, _ = _load_index_minute_30m_rows("000300.SH", index_minute_30m_dir=root)
    assert rows_second[-1]["close"] == 107.0


def test_build_market_index_risk_facts_surfaces_strong_readonly_state(tmp_path: Path) -> None:
    root = tmp_path / "index" / "daily"
    closes = [2000.0 + idx * 10.0 for idx in range(90)]
    for symbol in ("399006.SZ", "000300.SH", "000001.SH"):
        _write_index_csv(root, symbol, closes)

    out = build_market_index_risk_facts(as_of_date="2026-04-15", index_daily_dir=root)
    multi_index_read = _require_json_dict(out["multi_index_read"])
    strong_confirmations = _require_json_dict(multi_index_read["strong_confirmations"])
    risk_floor_read = _require_json_dict(out["risk_floor_read"])

    assert out["status"] == "ready"
    assert out["formal_consumers"] == []
    assert out["formal_latest_written"] is False
    assert multi_index_read["bucket_4_state"] == "strong"
    assert multi_index_read["risk_floor_state"] == "normal"
    assert multi_index_read["cap_if_promoted"] == 0.30
    assert multi_index_read["cap_policy"] == "strong_equals_normal_30pct_no_auto_boost"
    assert strong_confirmations["ret60_gt_5pct_count"] == 3
    assert risk_floor_read["bucket"] == "normal"
    assert out["no_behavior_change"] is True


def test_build_market_index_risk_facts_keeps_position_sizing_compat_short_risk(tmp_path: Path) -> None:
    root = tmp_path / "index" / "daily"
    closes = [3000.0] * 70 + [2990.0, 2980.0, 2970.0, 2960.0, 2950.0, 2940.0, 2930.0, 2920.0, 2910.0, 2900.0]
    _write_index_csv(root, "399006.SZ", closes)
    _write_index_csv(root, "000300.SH", [4000.0 + idx for idx in range(80)])
    _write_index_csv(root, "000001.SH", [3200.0 + idx for idx in range(80)])

    out = build_market_index_risk_facts(as_of_date="2026-03-30", index_daily_dir=root)

    compat = _require_json_dict(out["risk_floor_read"])
    multi_index_read = _require_json_dict(out["multi_index_read"])
    split_only_floor = _require_json_dict(multi_index_read["split_only_floor"])
    assert compat["bucket"] == "short_risk"
    assert compat["cap"] == 0.20
    assert compat["reason"] == "ret3_nonpositive_and_ret10_weak"
    assert compat["facts_only"] is True
    assert multi_index_read["bucket_4_state"] == "short_risk"
    assert multi_index_read["cap_if_promoted"] == 0.20
    assert split_only_floor["compat_bucket"] == "short_risk"


def test_build_market_index_risk_facts_split_only_floor_prevents_risk_relax(tmp_path: Path) -> None:
    root = tmp_path / "index" / "daily"
    choppy_weak = [3000.0] * 65 + [2950.0, 2900.0, 2850.0, 2800.0, 2750.0, 2700.0, 2700.0, 2700.0, 2700.0, 2700.0]
    broad_normal = [4000.0 + idx for idx in range(75)]
    _write_index_csv(root, "399006.SZ", choppy_weak)
    _write_index_csv(root, "000300.SH", broad_normal)
    _write_index_csv(root, "000001.SH", broad_normal)

    out = build_market_index_risk_facts(as_of_date="2026-03-30", index_daily_dir=root)

    risk_floor_read = _require_json_dict(out["risk_floor_read"])
    multi = _require_json_dict(out["multi_index_read"])
    raw_multi = _require_json_dict(multi["raw_multi_index_read"])
    assert risk_floor_read["bucket"] == "short_risk"
    assert multi["bucket_4_state"] == "short_risk"
    assert multi["cap_if_promoted"] == 0.20
    assert multi["reason"] == "position_sizing_compat_short_risk_preserved_split_only_floor"
    assert raw_multi["bucket_4_state"] != "short_risk"


def test_build_market_index_risk_facts_split_only_floor_does_not_tighten_compat_normal(tmp_path: Path) -> None:
    root = tmp_path / "index" / "daily"
    compat_normal = [3000.0 + idx * 2.0 for idx in range(90)]
    broad_weak = [4000.0] * 80 + [3980.0, 3960.0, 3940.0, 3920.0, 3900.0, 3880.0, 3860.0, 3840.0, 3820.0, 3800.0]
    _write_index_csv(root, "399006.SZ", compat_normal)
    _write_index_csv(root, "000300.SH", broad_weak)
    _write_index_csv(root, "000001.SH", broad_weak)

    out = build_market_index_risk_facts(as_of_date="2026-04-15", index_daily_dir=root)

    risk_floor_read = _require_json_dict(out["risk_floor_read"])
    multi = _require_json_dict(out["multi_index_read"])
    raw_multi = _require_json_dict(multi["raw_multi_index_read"])
    assert risk_floor_read["bucket"] == "normal"
    assert raw_multi["bucket_4_state"] == "short_risk"
    assert multi["bucket_4_state"] == "normal"
    assert multi["cap_if_promoted"] == 0.30
    assert multi["reason"] == "compat_normal_preserved_multi_index_risk_readonly"


def test_build_market_index_risk_facts_degrades_without_required_indices(tmp_path: Path) -> None:
    root = tmp_path / "index" / "daily"
    _write_index_csv(root, "399006.SZ", [3000.0 + idx for idx in range(80)])

    out = build_market_index_risk_facts(as_of_date="2026-03-30", index_daily_dir=root)

    assert out["status"] == "degraded"
    multi_index_read = _require_json_dict(out["multi_index_read"])
    index_facts = _require_json_dict(out["index_facts"])
    broad_index_facts = _require_json_dict(index_facts["000300.SH"])
    risk_floor_read = _require_json_dict(out["risk_floor_read"])
    assert multi_index_read["bucket_4_state"] == "unknown"
    assert broad_index_facts["status"] == "degraded"
    assert risk_floor_read["bucket"] == "normal"


def test_build_market_index_risk_facts_adds_drawdown_volatility_and_amount_shadow_fields(tmp_path: Path) -> None:
    root = tmp_path / "index" / "daily"
    closes = [2000.0 + idx * 9.0 + (3.0 if idx % 2 == 0 else -3.0) for idx in range(90)]
    amounts = [1000.0 + idx * 10.0 for idx in range(90)]
    for symbol in ("399006.SZ", "000300.SH", "000001.SH"):
        _write_index_csv(root, symbol, closes, amounts=amounts)

    out = build_market_index_risk_facts(as_of_date="2026-04-15", index_daily_dir=root)

    index_facts = _require_json_dict(out["index_facts"])
    facts = _require_json_dict(index_facts["399006.SZ"])
    drawdowns = _require_json_dict(facts["drawdowns"])
    volatility = _require_json_dict(facts["volatility"])
    amount = _require_json_dict(facts["amount"])
    multi_index_read = _require_json_dict(out["multi_index_read"])
    avg_drawdowns = _require_json_dict(multi_index_read["avg_drawdowns"])
    avg_volatility = _require_json_dict(multi_index_read["avg_volatility"])
    avg_amount_percentiles = _require_json_dict(multi_index_read["avg_amount_percentiles"])
    assert drawdowns["drawdown_20d"] is not None
    assert drawdowns["drawdown_60d"] is not None
    assert volatility["volatility_20d"] is not None
    assert volatility["volatility_60d"] is not None
    assert amount["latest_amount"] == amounts[-1]
    assert amount["amount_percentile_20d"] == 1.0
    assert amount["amount_percentile_60d"] == 1.0
    assert avg_drawdowns["drawdown_20d"] is not None
    assert avg_volatility["volatility_20d"] is not None
    assert avg_amount_percentiles["amount_percentile_20d"] == 1.0
    shadow_fact_fields = _require_json_list(out["shadow_fact_fields"])
    assert "amount.amount_percentile_60d" in shadow_fact_fields
    assert multi_index_read["bucket_4_state"] in {"strong", "normal"}


def test_build_market_index_risk_facts_marks_index_minute_30m_retired_even_with_files(tmp_path: Path) -> None:
    daily_root = tmp_path / "index" / "daily"
    minute_root = tmp_path / "index" / "minute_30m"
    closes = [2000.0 + idx * 10.0 for idx in range(90)]
    for symbol in ("399006.SZ", "000300.SH", "000001.SH"):
        _write_index_csv(daily_root, symbol, closes)
    for symbol in ("000300.SH", "000905.SH", "000852.SH", "399006.SZ"):
        _write_index_minute_30m_csv(
            minute_root,
            symbol,
            closes=[100.0, 101.0, 102.0, 101.0, 100.0, 99.0, 98.0, 97.0],
        )

    out = build_market_index_risk_facts(
        as_of_date="2026-04-15",
        index_daily_dir=daily_root,
        index_minute_30m_dir=minute_root,
    )

    minute_read = _require_json_dict(out["index_minute_30m_read"])
    assert minute_read["status"] == "retired"
    assert minute_read["reason"] == "idx_mins_permission_unavailable_retired"
    assert minute_read["facts_only"] is True
    assert minute_read["no_behavior_change"] is True
    assert minute_read["formal_consumers"] == []
    assert minute_read["ready_count"] == 0
    assert minute_read["required_count"] == 0
    assert minute_read["index_facts"] == {}
    shadow_fact_fields = _require_json_list(out["shadow_fact_fields"])
    assert "index_minute_30m_read.session_facts.retired_continuous_fields" not in shadow_fact_fields
    risk_floor_read = _require_json_dict(out["risk_floor_read"])
    multi_index_read = _require_json_dict(out["multi_index_read"])
    assert risk_floor_read["bucket"] == "normal"
    assert multi_index_read["bucket_4_state"] == "strong"


def test_build_market_index_risk_facts_keeps_index_minute_30m_retired_without_files(tmp_path: Path) -> None:
    daily_root = tmp_path / "index" / "daily"
    minute_root = tmp_path / "index" / "minute_30m"
    closes = [2000.0 + idx * 10.0 for idx in range(90)]
    for symbol in ("399006.SZ", "000300.SH", "000001.SH"):
        _write_index_csv(daily_root, symbol, closes)

    out = build_market_index_risk_facts(
        as_of_date="2026-04-15",
        index_daily_dir=daily_root,
        index_minute_30m_dir=minute_root,
    )

    assert out["status"] == "ready"
    minute_read = _require_json_dict(out["index_minute_30m_read"])
    assert minute_read["status"] == "retired"
    assert minute_read["reason"] == "idx_mins_permission_unavailable_retired"
    assert minute_read["ready_count"] == 0
    assert minute_read["required_count"] == 0
    assert minute_read["formal_consumers"] == []
    assert minute_read["index_facts"] == {}
