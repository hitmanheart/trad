"""Dashboard数据适配器

为UI层提供统一的数据接口，包括仪表盘指标、股票池概览、交易记录等。
支持多种数据源注入和默认文件读取机制。
"""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

logger = logging.getLogger(__name__)


def error_handler(default_value=None):
    """错误处理装饰器"""
    def decorator(func):
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Exception as e:
                logger.error(f"数据获取失败 {func.__name__}: {e}")
                # 返回合适的默认值
                if default_value is not None:
                    return default_value
                if "DataFrame" in str(func.__annotations__.get("return", "")):
                    return pd.DataFrame()
                return None
        return wrapper
    return decorator


def format_number(value: float) -> str:
    """格式化数字显示"""
    if value is None:
        return "-"
    if abs(value) >= 1e8:
        return f"{value/1e8:.2f}亿"
    if abs(value) >= 1e4:
        return f"{value/1e4:.2f}万"
    return f"{value:.2f}"


def format_pct(value: float) -> str:
    """格式化百分比显示"""
    if value is None:
        return "-"
    return f"{value:.2f}%"


def format_delta(value: float) -> str:
    """格式化变化量显示"""
    if value is None:
        return "-"
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.2f}%"


@dataclass
class DashboardMetrics:
    """仪表盘核心指标数据类"""

    today_return_pct: float = 0.0
    today_return_delta_pct: float = 0.0
    portfolio_value: float = 0.0
    portfolio_value_delta: float = 0.0
    total_positions: int = 0
    active_strategies: int = 0

    def to_display(self) -> dict[str, str]:
        """转换为UI显示格式"""
        return {
            "今日收益率": format_pct(self.today_return_pct),
            "今日收益率变化": format_delta(self.today_return_delta_pct),
            "组合价值": format_number(self.portfolio_value),
            "组合价值变化": format_number(self.portfolio_value_delta),
            "持仓数量": str(self.total_positions),
            "活跃策略": str(self.active_strategies),
        }


class DashboardDataAdapter:
    """Dashboard数据适配器"""

    def __init__(self):
        self.data_fetchers: dict[str, Callable] = {}

    @error_handler(default_value=DashboardMetrics())
    def get_dashboard_metrics(self) -> DashboardMetrics:
        """获取仪表盘核心指标
        
        - 返回 DashboardMetrics，UI可通过 .to_display() 获取展示用文本
        """
        # 优先使用注入的数据获取器
        if "dashboard_metrics" in self.data_fetchers:
            return self.data_fetchers["dashboard_metrics"]()

        # 默认尝试读取 data/dashboard_metrics.csv 或 json（若不存在则空数据）
        data_file = Path("data/dashboard_metrics.csv")
        if data_file.exists():
            df = pd.read_csv(data_file)
            if not df.empty:
                # 约定首行包含最新指标
                row = df.iloc[0]
                return DashboardMetrics(
                    today_return_pct=row.get("today_return_pct", 0.0),
                    today_return_delta_pct=row.get("today_return_delta_pct", 0.0),
                    portfolio_value=row.get("portfolio_value", 0.0),
                    portfolio_value_delta=row.get("portfolio_value_delta", 0.0),
                    total_positions=int(row.get("total_positions", 0)),
                    active_strategies=int(row.get("active_strategies", 0)),
                )

        # JSON 格式备选
        json_file = Path("data/dashboard_metrics.json")
        if json_file.exists():
            with open(json_file, encoding="utf-8") as f:
                data = json.load(f)
                return DashboardMetrics(**data)

        # 返回空数据
        return DashboardMetrics()

    def register_data_fetcher(self, key: str, fetcher: Callable):
        """注册数据获取器"""
        self.data_fetchers[key] = fetcher
        logger.info(f"已注册数据获取器: {key}")

    @error_handler(default_value=pd.DataFrame())
    def get_stock_pool_overview(self) -> pd.DataFrame:
        """获取股票池概览
        - 可注入 fetcher() -> DataFrame，自定义数据来源
        """
        # 默认列结构
        columns = ["股票代码", "股票名称", "最新价", "涨跌幅", "市值"]

        # 优先使用注入的数据获取器
        if "stock_pool_overview" in self.data_fetchers:
            df = self.data_fetchers["stock_pool_overview"]()
            return self._ensure_columns(df, columns)

        # 默认读取文件
        data_file = Path("data/stock_pool_overview.csv")
        if data_file.exists():
            df = pd.read_csv(data_file)
            return self._ensure_columns(df, columns)

        # 返回空DataFrame但保持列结构
        return pd.DataFrame(columns=columns)

    @error_handler(default_value=pd.DataFrame())
    def get_recent_trades(self, limit: int = 10) -> pd.DataFrame:
        """获取最近交易记录
        - 可注入 fetcher() -> DataFrame
        """
        columns = ["时间", "股票代码", "股票名称", "操作", "数量", "价格", "金额"]

        # 优先使用注入的数据获取器
        if "recent_trades" in self.data_fetchers:
            df = self.data_fetchers["recent_trades"]()
            if not df.empty and limit > 0:
                df = df.head(limit)
            return self._ensure_columns(df, columns)

        # 默认读取文件
        data_file = Path("data/recent_trades.csv")
        if data_file.exists():
            df = pd.read_csv(data_file)
            if not df.empty and limit > 0:
                df = df.head(limit)
            return self._ensure_columns(df, columns)

        # 返回空DataFrame但保持列结构
        return pd.DataFrame(columns=columns)

    @error_handler(default_value=pd.DataFrame())
    def get_strategy_performance(self) -> pd.DataFrame:
        """获取策略表现数据"""
        columns = ["策略名称", "今日收益率", "累计收益率", "最大回撤", "夏普比率", "状态"]

        # 优先使用注入的数据获取器
        if "strategy_performance" in self.data_fetchers:
            df = self.data_fetchers["strategy_performance"]()
            return self._ensure_columns(df, columns)

        # 默认读取文件
        data_file = Path("data/strategy_performance.csv")
        if data_file.exists():
            df = pd.read_csv(data_file)
            return self._ensure_columns(df, columns)

        # 返回空DataFrame但保持列结构
        return pd.DataFrame(columns=columns)

    def _ensure_columns(self, df: pd.DataFrame, required_columns: list[str]) -> pd.DataFrame:
        """仅保留需要的列并按顺序排列，缺失列补空"""
        if df.empty:
            return pd.DataFrame(columns=required_columns)

        # 添加缺失的列
        for col in required_columns:
            if col not in df.columns:
                df[col] = None

        # 按要求的顺序返回列
        return df[required_columns]


# 全局实例
dashboard_adapter = DashboardDataAdapter()


def get_dashboard_adapter() -> DashboardDataAdapter:
    """获取全局Dashboard数据适配器实例"""
    return dashboard_adapter


def get_dashboard_data_adapter() -> DashboardDataAdapter:
    """获取Dashboard数据适配器实例（别名函数）"""
    return dashboard_adapter
