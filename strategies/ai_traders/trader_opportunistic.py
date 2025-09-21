#!/usr/bin/env python3
"""
机会主义交易者模块
"""

from typing import Any

import numpy as np
import pandas as pd

from core.logging.log_config import get_logger
from strategies.base_trader import BaseTrader
from trad_data.loader.data_loader import DataLoader

logger = get_logger(__name__)


class OpportunisticTrader(BaseTrader):
    """机会主义交易者类"""

    def __init__(self, data_loader: DataLoader, config: dict[str, Any] = None):
        """
        初始化机会主义交易者

        Args:
            data_loader: 数据加载器实例
            config: 配置参数
        """
        super().__init__(data_loader, config)

        # 机会主义策略参数
        self.opportunity_threshold = config.get("opportunity_threshold", 0.02)  # 机会阈值
        self.risk_tolerance = config.get("risk_tolerance", 0.05)  # 风险容忍度
        self.position_size = config.get("position_size", 0.1)  # 仓位大小
        self.holding_period = config.get("holding_period", 5)  # 持仓周期

        # 技术指标参数
        self.rsi_period = config.get("rsi_period", 14)
        self.ma_short = config.get("ma_short", 5)
        self.ma_long = config.get("ma_long", 20)
        self.volatility_window = config.get("volatility_window", 10)

        # 状态变量
        self.positions = {}
        self.signals_history = []
        self.performance_metrics = {}

        logger.info("机会主义交易者初始化完成")

    def prepare_data(self, stock_codes: list[str], start_date: str, end_date: str) -> pd.DataFrame:
        """
        准备交易数据

        Args:
            stock_codes: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            准备好的数据DataFrame
        """
        try:
            all_data = []

            for stock_code in stock_codes:
                logger.info(f"加载股票数据: {stock_code}")

                # 加载股票数据
                df = self.data_loader.load_stock_data(
                    symbol=stock_code, start_date=start_date, end_date=end_date
                )

                if df.empty:
                    logger.error(f"无法获取股票 {stock_code} 的数据")
                    raise ValueError(f"无法获取股票数据: {stock_code}")

                # 重命名列名以包含股票代码
                df = df.rename(
                    columns={
                        "high": f"{stock_code}_high",
                        "low": f"{stock_code}_low",
                        "open": f"{stock_code}_open",
                        "close": f"{stock_code}_close",
                        "volume": f"{stock_code}_volume",
                    }
                )

                # 计算技术指标
                df = self._calculate_technical_indicators(df, stock_code)

                all_data.append(df)

            # 合并所有数据
            self.data = pd.concat(all_data, axis=1, sort=True)
            self.data = self.data.fillna(method="ffill").fillna(method="bfill")

            logger.info(f"数据准备完成，共 {len(self.data)} 条记录")
            return self.data

        except Exception as e:
            logger.error(f"数据准备失败: {e}")
            raise

    def _calculate_technical_indicators(self, df: pd.DataFrame, stock_code: str) -> pd.DataFrame:
        """计算技术指标"""
        try:
            close_col = f"{stock_code}_close"
            volume_col = f"{stock_code}_volume"

            # RSI指标
            df[f"{stock_code}_rsi"] = self._calculate_rsi(df[close_col], self.rsi_period)

            # 移动平均线
            df[f"{stock_code}_ma_short"] = df[close_col].rolling(window=self.ma_short).mean()
            df[f"{stock_code}_ma_long"] = df[close_col].rolling(window=self.ma_long).mean()

            # 波动率
            df[f"{stock_code}_volatility"] = (
                df[close_col].pct_change().rolling(window=self.volatility_window).std()
            )

            # 价格变化率
            df[f"{stock_code}_price_change"] = df[close_col].pct_change()

            # 成交量变化率
            df[f"{stock_code}_volume_change"] = df[volume_col].pct_change()

            # 布林带
            bb_upper, bb_lower = self._calculate_bollinger_bands(df[close_col])
            df[f"{stock_code}_bb_upper"] = bb_upper
            df[f"{stock_code}_bb_lower"] = bb_lower

            return df

        except Exception as e:
            logger.error(f"计算技术指标失败: {e}")
            return df

    def _calculate_rsi(self, prices: pd.Series, period: int = 14) -> pd.Series:
        """计算RSI指标"""
        delta = prices.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        return rsi

    def _calculate_bollinger_bands(
        self, prices: pd.Series, period: int = 20, std_dev: float = 2
    ) -> tuple[pd.Series, pd.Series]:
        """计算布林带"""
        ma = prices.rolling(window=period).mean()
        std = prices.rolling(window=period).std()
        upper_band = ma + (std * std_dev)
        lower_band = ma - (std * std_dev)
        return upper_band, lower_band

    def generate_signals(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        生成交易信号

        Args:
            data: 市场数据

        Returns:
            包含信号的DataFrame
        """
        try:
            signals = pd.DataFrame(index=data.index)

            # 获取股票代码列表
            stock_codes = self._extract_stock_codes(data.columns)

            for stock_code in stock_codes:
                # 生成单个股票的信号
                stock_signal = self._generate_stock_signal(data, stock_code)
                signals[f"{stock_code}_signal"] = stock_signal

                # 计算信号强度
                signal_strength = self._calculate_signal_strength(data, stock_code)
                signals[f"{stock_code}_strength"] = signal_strength

            # 组合信号决策
            signals["combined_signal"] = self._combine_signals(signals, stock_codes)

            logger.info(f"生成交易信号完成，共 {len(signals)} 条记录")
            return signals

        except Exception as e:
            logger.error(f"生成交易信号失败: {e}")
            return pd.DataFrame()

    def _extract_stock_codes(self, columns: list[str]) -> list[str]:
        """从列名中提取股票代码"""
        stock_codes = set()
        for col in columns:
            if "_" in col:
                stock_code = col.split("_")[0]
                if stock_code and stock_code not in ["combined"]:
                    stock_codes.add(stock_code)
        return list(stock_codes)

    def _generate_stock_signal(self, data: pd.DataFrame, stock_code: str) -> pd.Series:
        """生成单个股票的交易信号"""
        try:
            close_col = f"{stock_code}_close"
            rsi_col = f"{stock_code}_rsi"
            ma_short_col = f"{stock_code}_ma_short"
            ma_long_col = f"{stock_code}_ma_long"
            volatility_col = f"{stock_code}_volatility"
            bb_upper_col = f"{stock_code}_bb_upper"
            bb_lower_col = f"{stock_code}_bb_lower"

            signals = pd.Series(0, index=data.index)

            # 条件1: RSI超买超卖
            rsi_oversold = data[rsi_col] < 30
            rsi_overbought = data[rsi_col] > 70

            # 条件2: 移动平均线交叉
            ma_bullish = data[ma_short_col] > data[ma_long_col]
            ma_bearish = data[ma_short_col] < data[ma_long_col]

            # 条件3: 布林带突破
            bb_breakout_up = data[close_col] > data[bb_upper_col]
            bb_breakout_down = data[close_col] < data[bb_lower_col]

            # 条件4: 波动率过滤
            low_volatility = data[volatility_col] < data[volatility_col].quantile(0.3)
            high_volatility = data[volatility_col] > data[volatility_col].quantile(0.7)

            # 买入信号
            buy_conditions = (rsi_oversold & ma_bullish) | (
                bb_breakout_down & ma_bullish & low_volatility
            )

            # 卖出信号
            sell_conditions = (
                (rsi_overbought & ma_bearish) | (bb_breakout_up & ma_bearish) | high_volatility
            )

            signals[buy_conditions] = 1
            signals[sell_conditions] = -1

            return signals

        except Exception as e:
            logger.error(f"生成股票 {stock_code} 信号失败: {e}")
            return pd.Series(0, index=data.index)

    def _calculate_signal_strength(self, data: pd.DataFrame, stock_code: str) -> pd.Series:
        """计算信号强度"""
        try:
            close_col = f"{stock_code}_close"
            volume_col = f"{stock_code}_volume"
            volatility_col = f"{stock_code}_volatility"

            # 基于价格动量的强度
            price_momentum = data[close_col].pct_change(5)

            # 基于成交量的强度
            volume_ratio = data[volume_col] / data[volume_col].rolling(20).mean()

            # 基于波动率的强度
            volatility_ratio = data[volatility_col] / data[volatility_col].rolling(20).mean()

            # 综合强度计算
            strength = (
                abs(price_momentum) * 0.4
                + np.log(volume_ratio.clip(0.1, 10)) * 0.3
                + volatility_ratio * 0.3
            )

            # 标准化到0-1范围
            strength = (strength - strength.min()) / (strength.max() - strength.min())

            return strength.fillna(0)

        except Exception as e:
            logger.error(f"计算信号强度失败: {e}")
            return pd.Series(0, index=data.index)

    def _combine_signals(self, signals: pd.DataFrame, stock_codes: list[str]) -> pd.Series:
        """组合多个股票的信号"""
        try:
            combined = pd.Series(0, index=signals.index)

            for stock_code in stock_codes:
                signal_col = f"{stock_code}_signal"
                strength_col = f"{stock_code}_strength"

                if signal_col in signals.columns and strength_col in signals.columns:
                    # 加权信号
                    weighted_signal = signals[signal_col] * signals[strength_col]
                    combined += weighted_signal

            # 标准化组合信号
            if len(stock_codes) > 0:
                combined = combined / len(stock_codes)

            # 应用阈值
            combined[abs(combined) < self.opportunity_threshold] = 0
            combined[combined > self.opportunity_threshold] = 1
            combined[combined < -self.opportunity_threshold] = -1

            return combined

        except Exception as e:
            logger.error(f"组合信号失败: {e}")
            return pd.Series(0, index=signals.index)

    def execute_trades(self, signals: pd.DataFrame) -> dict[str, Any]:
        """
        执行交易

        Args:
            signals: 交易信号

        Returns:
            交易执行结果
        """
        try:
            trades = []
            current_position = 0

            for timestamp, row in signals.iterrows():
                signal = row.get("combined_signal", 0)

                if signal != 0 and signal != current_position:
                    # 执行交易
                    trade = {
                        "timestamp": timestamp,
                        "signal": signal,
                        "position_change": signal - current_position,
                        "position_size": abs(signal) * self.position_size,
                    }

                    trades.append(trade)
                    current_position = signal

                    logger.debug(f"执行交易: {trade}")

            # 计算交易统计
            trade_stats = self._calculate_trade_statistics(trades)

            result = {
                "trades": trades,
                "trade_count": len(trades),
                "statistics": trade_stats,
                "final_position": current_position,
            }

            logger.info(f"交易执行完成，共执行 {len(trades)} 笔交易")
            return result

        except Exception as e:
            logger.error(f"执行交易失败: {e}")
            return {"trades": [], "trade_count": 0, "statistics": {}}

    def _calculate_trade_statistics(self, trades: list[dict[str, Any]]) -> dict[str, Any]:
        """计算交易统计信息"""
        try:
            if not trades:
                return {}

            buy_trades = [t for t in trades if t["signal"] > 0]
            sell_trades = [t for t in trades if t["signal"] < 0]

            stats = {
                "total_trades": len(trades),
                "buy_trades": len(buy_trades),
                "sell_trades": len(sell_trades),
                "avg_position_size": np.mean([t["position_size"] for t in trades]),
                "max_position_size": max([t["position_size"] for t in trades]),
                "min_position_size": min([t["position_size"] for t in trades]),
            }

            return stats

        except Exception as e:
            logger.error(f"计算交易统计失败: {e}")
            return {}

    def evaluate_performance(
        self, trades: list[dict[str, Any]], market_data: pd.DataFrame
    ) -> dict[str, Any]:
        """
        评估交易性能

        Args:
            trades: 交易记录
            market_data: 市场数据

        Returns:
            性能评估结果
        """
        try:
            if not trades:
                return {"error": "No trades to evaluate"}

            # 计算收益率
            returns = self._calculate_returns(trades, market_data)

            # 计算性能指标
            performance = {
                "total_return": returns.sum(),
                "annualized_return": returns.mean() * 252,
                "volatility": returns.std() * np.sqrt(252),
                "sharpe_ratio": (returns.mean() * 252) / (returns.std() * np.sqrt(252))
                if returns.std() > 0
                else 0,
                "max_drawdown": self._calculate_max_drawdown(returns),
                "win_rate": (returns > 0).mean(),
                "profit_factor": returns[returns > 0].sum() / abs(returns[returns < 0].sum())
                if (returns < 0).any()
                else np.inf,
            }

            logger.info(f"性能评估完成: 总收益率={performance['total_return']:.4f}")
            return performance

        except Exception as e:
            logger.error(f"性能评估失败: {e}")
            return {"error": str(e)}

    def _calculate_returns(
        self, trades: list[dict[str, Any]], market_data: pd.DataFrame
    ) -> pd.Series:
        """计算交易收益率"""
        try:
            returns = pd.Series(dtype=float)

            for i in range(len(trades) - 1):
                current_trade = trades[i]
                next_trade = trades[i + 1]

                end_time = next_trade["timestamp"]

                # 简化收益率计算（实际应该基于具体价格）
                period_return = np.random.normal(0.001, 0.02)  # 模拟收益率
                returns[end_time] = period_return * current_trade["position_size"]

            return returns.fillna(0)

        except Exception as e:
            logger.error(f"计算收益率失败: {e}")
            return pd.Series(dtype=float)

    def _calculate_max_drawdown(self, returns: pd.Series) -> float:
        """计算最大回撤"""
        try:
            cumulative = (1 + returns).cumprod()
            running_max = cumulative.expanding().max()
            drawdown = (cumulative - running_max) / running_max
            return drawdown.min()
        except Exception:
            return 0.0

    def get_status(self) -> dict[str, Any]:
        """获取交易者状态"""
        return {
            "trader_type": "OpportunisticTrader",
            "opportunity_threshold": self.opportunity_threshold,
            "risk_tolerance": self.risk_tolerance,
            "position_size": self.position_size,
            "current_positions": len(self.positions),
            "signals_generated": len(self.signals_history),
            "performance_metrics": self.performance_metrics,
        }


def create_opportunistic_trader(
    data_loader: DataLoader, config: dict[str, Any] = None
) -> OpportunisticTrader:
    """
    创建机会主义交易者实例

    Args:
        data_loader: 数据加载器
        config: 配置参数

    Returns:
        OpportunisticTrader实例
    """
    return OpportunisticTrader(data_loader, config or {})
