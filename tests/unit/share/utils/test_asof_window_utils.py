"""
文件路径：tests/unit/share/utils/test_asof_window_utils.py
文件名：test_asof_window_utils.py
文件职责：验证 share 层公共 as_of 防前视 helper 的 `<= as_of_date` 截断语义。
"""

from __future__ import annotations

import pandas as pd

from share.utils.asof_window_utils import slice_history_df_until_as_of, summarize_asof_slice


def _build_df() -> pd.DataFrame:
    return pd.DataFrame(
        {"close": [10.0, 11.0, 12.0]},
        index=pd.to_datetime(["2026-05-26", "2026-05-28", "2026-05-30"]),
    )


def _format_datetime_index(index: pd.Index) -> list[str]:
    assert isinstance(index, pd.DatetimeIndex)
    return list(index.strftime("%Y-%m-%d"))


def test_slice_history_df_until_as_of_keeps_rows_on_exact_trade_day() -> None:
    hist = slice_history_df_until_as_of(df=_build_df(), as_of_date="2026-05-28")

    assert _format_datetime_index(hist.index) == ["2026-05-26", "2026-05-28"]


def test_slice_history_df_until_as_of_does_not_leak_future_row_on_non_trade_day() -> None:
    hist = slice_history_df_until_as_of(df=_build_df(), as_of_date="2026-05-29")

    assert _format_datetime_index(hist.index) == ["2026-05-26", "2026-05-28"]


def test_slice_history_df_until_as_of_returns_empty_when_as_of_before_first_row() -> None:
    hist = slice_history_df_until_as_of(df=_build_df(), as_of_date="2026-05-20")

    assert hist.empty


def test_summarize_asof_slice_reports_last_index_without_future_leak() -> None:
    summary = summarize_asof_slice(df=_build_df(), as_of_date="2026-05-29")

    assert summary["status"] == "ok"
    assert summary["row_count"] == 2
    assert summary["last_index"] == "2026-05-28"
