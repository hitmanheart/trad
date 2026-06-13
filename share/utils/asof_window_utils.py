"""
文件路径：share/utils/asof_window_utils.py
文件名：asof_window_utils.py
文件职责：
- 提供 share 层公共的 `as_of_date` 防前视窗口截断 helper；
- 统一"只允许使用 <= as_of_date 的历史行"这一时间轴语义；
- 先服务逐票逐日特征/快照类场景，避免各模块重复发明第二套截断逻辑。
"""

from __future__ import annotations

from typing import Any

import pandas as pd


def slice_history_df_until_as_of(
    *,
    df: pd.DataFrame,
    as_of_date: str,
) -> pd.DataFrame:
    """返回 `df` 中时间轴 `<= as_of_date` 的历史切片。

    约束：
    - 调用方应先把时间轴标准化为 `DatetimeIndex`；
    - helper 自身不造数据、不补默认值；
    - 若 `as_of_date` 非交易日，也必须严格取 `<= as_of_date` 的最后一根历史行，
      不允许把下一根未来行切进来。
    """
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return pd.DataFrame()
    if not isinstance(df.index, pd.DatetimeIndex):
        return pd.DataFrame()

    try:
        base_ts = pd.Timestamp(as_of_date).normalize()
    except (TypeError, ValueError):
        return pd.DataFrame()

    try:
        pos_last_le = int(df.index.searchsorted(base_ts, side="right")) - 1
    except (TypeError, ValueError, KeyError, AttributeError):
        return pd.DataFrame()
    if pos_last_le < 0 or pos_last_le >= len(df.index):
        return pd.DataFrame()

    hist = df.iloc[: pos_last_le + 1].copy()
    return hist if not hist.empty else pd.DataFrame()


def summarize_asof_slice(
    *,
    df: pd.DataFrame,
    as_of_date: str,
) -> dict[str, Any]:
    """只读诊断摘要：帮助解释公共 helper 的截断结果。"""
    hist = slice_history_df_until_as_of(df=df, as_of_date=as_of_date)
    if hist.empty:
        return {
            "status": "empty",
            "as_of_date": str(as_of_date),
            "row_count": 0,
            "first_index": None,
            "last_index": None,
        }
    return {
        "status": "ok",
        "as_of_date": str(as_of_date),
        "row_count": int(len(hist)),
        "first_index": str(pd.Timestamp(hist.index[0]).date()),
        "last_index": str(pd.Timestamp(hist.index[-1]).date()),
    }


__all__ = [
    "slice_history_df_until_as_of",
    "summarize_asof_slice",
]
