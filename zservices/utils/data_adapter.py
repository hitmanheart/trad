"""数据适配器配置
- 提供统一的数据获取接口，屏蔽底层数据源差异
- 对外暴露空状态安全的结果，便于UI接口使用
"""

from __future__ import annotations

import os
from pathlib import Path
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pandas as pd

from config.path_manager import get_path_manager

from zinfra.base.audit import audit_logger, generate_trace_id
from zinfra.utils.error_handler import error_handler

# -----------------------------
#  数据结构定义
# -----------------------------


@dataclass
class DashboardMetrics:
    """仪表板指标数据类"""

    today_return_pct: float | None = None
    today_return_delta_pct: float | None = None
    portfolio_value: float | None = None
    portfolio_value_delta: float | None = None
    todays_trades: int | None = None
    todays_trades_delta: int | None = None
    win_rate_pct: float | None = None
    win_rate_delta_pct: float | None = None

    # 专供UI展示的格式化方法
    def to_display(self) -> dict[str, dict[str, str]]:
        return {
            "today_return": {
                "value": _format_pct(self.today_return_pct),
                "delta": _format_pct(self.today_return_delta_pct, with_sign=True),
            },
            "portfolio_value": {
                "value": _format_currency(self.portfolio_value),
                "delta": _format_currency(self.portfolio_value_delta, with_sign=True),
            },
            "todays_trades": {
                "value": _format_int(self.todays_trades, suffix="笔"),
                "delta": _format_int(self.todays_trades_delta, with_sign=True, suffix="笔"),
            },
            "win_rate": {
                "value": _format_pct(self.win_rate_pct),
                "delta": _format_pct(self.win_rate_delta_pct, with_sign=True),
            },
        }


# -----------------------------
# 内部工具方法 - 格式化函数
# -----------------------------


def _ui_artifacts_root() -> Path:
    return get_path_manager().get_temp_dir("ui")


def _format_pct(value: float | None, with_sign: bool = False) -> str:
    if value is None:
        return "-"
    sign = "+" if with_sign and value >= 0 else "" if with_sign else ""
    return f"{sign}{value:.1f}%"


def _format_currency(value: float | None, with_sign: bool = False) -> str:
    if value is None:
        return "-"
    sign = "+" if with_sign and value >= 0 else "" if with_sign else ""
    # 以人民币计，千分位展示
    return f"{sign}¥{value:,.0f}"


def _format_int(value: int | None, with_sign: bool = False, suffix: str = "") -> str:
    if value is None:
        return "-"
    sign = "+" if with_sign and value >= 0 else "" if with_sign else ""
    return f"{sign}{value}{suffix}"


# -----------------------------
# 对外数据获取接口
# -----------------------------


def get_dashboard_metrics(provider: Callable[[], dict[str, Any]] | None = None) -> DashboardMetrics:
    """获取仪表板指标

    - 支持通过 provider 注入数据，如未提供则尝试从默认文件读取，否则返回空
    - 返回 DashboardMetrics UI 通过 .to_display() 获取展示文本
    """
    trace_id = generate_trace_id()
    try:
        data: dict[str, Any]
        if provider is not None:
            data = provider() or {}
        else:
            ui_root = _ui_artifacts_root()
            metrics_csv = ui_root / "dashboard_metrics.csv"
            metrics_json = ui_root / "dashboard_metrics.json"
            legacy_csv = Path("data") / "dashboard_metrics.csv"
            legacy_json = Path("data") / "dashboard_metrics.json"
            data = {}
            if metrics_csv.exists():
                try:
                    df = pd.read_csv(metrics_csv)
                    if not df.empty:
                        # 约定首行包含最新指标
                        data = df.iloc[0].to_dict()
                except Exception as e:
                    audit_logger.log(
                        "ui_data_adapter",
                        {"trace_id": trace_id, "stage": "metrics_csv_read", "error": str(e)},
                        trace_id=trace_id,
                    )
            elif metrics_json.exists():
                try:
                    import json

                    with metrics_json.open(encoding="utf-8") as f:
                        data = json.load(f)
                except Exception as e:
                    audit_logger.log(
                        "ui_data_adapter",
                        {"trace_id": trace_id, "stage": "metrics_json_read", "error": str(e)},
                        trace_id=trace_id,
                    )
            elif legacy_csv.exists():
                audit_logger.log(
                    "ui_data_adapter",
                    {"trace_id": trace_id, "stage": "legacy_metrics_csv_path_used", "path": str(legacy_csv)},
                    trace_id=trace_id,
                )
                try:
                    df = pd.read_csv(legacy_csv)
                    if not df.empty:
                        data = df.iloc[0].to_dict()
                except Exception as e:
                    audit_logger.log(
                        "ui_data_adapter",
                        {"trace_id": trace_id, "stage": "legacy_metrics_csv_read", "error": str(e)},
                        trace_id=trace_id,
                    )
            elif legacy_json.exists():
                audit_logger.log(
                    "ui_data_adapter",
                    {"trace_id": trace_id, "stage": "legacy_metrics_json_path_used", "path": str(legacy_json)},
                    trace_id=trace_id,
                )
                try:
                    import json

                    with legacy_json.open(encoding="utf-8") as f:
                        data = json.load(f)
                except Exception as e:
                    audit_logger.log(
                        "ui_data_adapter",
                        {"trace_id": trace_id, "stage": "legacy_metrics_json_read", "error": str(e)},
                        trace_id=trace_id,
                    )
        metrics = DashboardMetrics(
            today_return_pct=_safe_float(data.get("today_return_pct")),
            today_return_delta_pct=_safe_float(data.get("today_return_delta_pct")),
            portfolio_value=_safe_float(data.get("portfolio_value")),
            portfolio_value_delta=_safe_float(data.get("portfolio_value_delta")),
            todays_trades=_safe_int(data.get("todays_trades")),
            todays_trades_delta=_safe_int(data.get("todays_trades_delta")),
            win_rate_pct=_safe_float(data.get("win_rate_pct")),
            win_rate_delta_pct=_safe_float(data.get("win_rate_delta_pct")),
        )
        return metrics
    except Exception as e:
        audit_logger.log(
            "ui_data_adapter",
            {"trace_id": trace_id, "stage": "metrics", "error": str(e)},
            trace_id=trace_id,
        )
        return DashboardMetrics()


@error_handler
def get_stock_pool_overview(
    fetcher: Callable[[], pd.DataFrame] | None = None,
) -> pd.DataFrame:
    """获取股票池概览

    - 支持fetcher() -> DataFrame 自定义数据源
    - 默认尝试读取 temp/ui/stock_pool.csv（兼容旧路径）
    - 空状态时返回空列的DataFrame 便于UI接口污染/判断
    """
    columns = ["股票代码", "股票名称", "价格", "涨跌幅", "市值"]
    if fetcher is not None:
        try:
            df = fetcher()
            if df is None:
                df = pd.DataFrame(columns=columns)
            return _ensure_columns(df, columns)
        except Exception:
            return pd.DataFrame(columns=columns)
    default_path = _ui_artifacts_root() / "stock_pool.csv"
    legacy_path = Path("data") / "stock_pool.csv"
    if default_path.exists():
        try:
            df = pd.read_csv(default_path)
            return _ensure_columns(df, columns)
        except Exception:
            return pd.DataFrame(columns=columns)
    if legacy_path.exists():
        try:
            df = pd.read_csv(legacy_path)
            return _ensure_columns(df, columns)
        except Exception:
            return pd.DataFrame(columns=columns)
    return pd.DataFrame(columns=columns)


@error_handler
def get_recent_trades(
    fetcher: Callable[[], pd.DataFrame] | None = None,
) -> pd.DataFrame:
    """获取近期交易记录

    - 支持fetcher() -> DataFrame
    - 默认尝试读取 temp/ui/trades/recent_trades.csv（兼容旧路径）
    - 空状态时返回空列的DataFrame
    """
    columns = ["时间", "股票", "操作", "价格", "数量"]
    if fetcher is not None:
        try:
            df = fetcher()
            if df is None:
                df = pd.DataFrame(columns=columns)
            return _ensure_columns(df, columns)
        except Exception:
            return pd.DataFrame(columns=columns)
    default_path = _ui_artifacts_root() / "trades" / "recent_trades.csv"
    legacy_path = Path("data") / "trades" / "recent_trades.csv"
    if default_path.exists():
        try:
            df = pd.read_csv(default_path)
            return _ensure_columns(df, columns)
        except Exception:
            return pd.DataFrame(columns=columns)
    if legacy_path.exists():
        try:
            df = pd.read_csv(legacy_path)
            return _ensure_columns(df, columns)
        except Exception:
            return pd.DataFrame(columns=columns)
    return pd.DataFrame(columns=columns)


# -----------------------------
# 内部工具类与方法 - 安全转换与列确保
# -----------------------------


def _safe_float(v: Any) -> float | None:
    try:
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return None
        return float(v)
    except Exception:
        return None


def _safe_int(v: Any) -> int | None:
    try:
        if v is None or (isinstance(v, float) and pd.isna(v)):
            return None
        return int(v)
    except Exception:
        return None


def _ensure_columns(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    # 仅保留需要的列并按顺序排列，缺失列则填充空值
    current_columns = list(df.columns)
    for col in columns:
        if col not in current_columns:
            df[col] = pd.Series(dtype="object")
    if set(columns).issubset(df.columns):
        return df[columns]
    return df
