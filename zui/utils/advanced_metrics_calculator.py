"""高级指标计算模块

提供回测训练页面所需的各类高级指标计算功能，包括：
- 风险调整收益指标
- 交易质量指标  
- 市场适应性指标
- 稳定性指标
- 模型特定指标
"""

import logging
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

logger = logging.getLogger(__name__)


class AdvancedMetricsCalculator:
    """高级指标计算器"""

    def __init__(self, portfolio_history: pd.DataFrame, trades: list[dict[str, Any]],
                 benchmark_data: pd.DataFrame | None = None):
        """初始化高级指标计算器
        
        Args:
            portfolio_history: 投资组合历史数据，包含date, total_value等字段
            trades: 交易记录列表，包含date, action, price, shares等字段
            benchmark_data: 基准数据（可选），用于相关性分析

        """
        self.portfolio_history = (
            portfolio_history.copy()
            if not portfolio_history.empty
            else pd.DataFrame()
        )
        self.trades = trades.copy() if trades else []
        self.benchmark_data = benchmark_data.copy() if benchmark_data is not None else None

        # 预处理数据
        self._preprocess_data()

    def _preprocess_data(self) -> None:
        """预处理数据，计算收益率等基础指标"""
        if not self.portfolio_history.empty:
            # 确保日期列存在且为datetime类型
            if "date" in self.portfolio_history.columns:
                self.portfolio_history["date"] = pd.to_datetime(self.portfolio_history["date"])
                self.portfolio_history = self.portfolio_history.sort_values("date")

            # 计算日收益率
            if "total_value" in self.portfolio_history.columns:
                self.portfolio_history["daily_return"] = (
                    self.portfolio_history["total_value"].pct_change(fill_method=None)
                )
                self.portfolio_history["cumulative_return"] = (
                    self.portfolio_history["total_value"] /
                    self.portfolio_history["total_value"].iloc[0] - 1
                )

        # 预处理交易数据
        if self.trades:
            for trade in self.trades:
                if "date" in trade:
                    trade["date"] = pd.to_datetime(trade["date"])

    # ==================== 风险调整收益指标 ====================

    def calculate_information_ratio(self, benchmark_return: float = 0.03) -> float:
        """计算信息比率 (Information Ratio)
        
        Args:
            benchmark_return: 基准年化收益率，默认3%
            
        Returns:
            信息比率值

        """
        try:
            if self.portfolio_history.empty or "daily_return" not in self.portfolio_history.columns:
                return 0.0

            returns = self.portfolio_history["daily_return"].dropna()
            if len(returns) < 2:
                return 0.0

            # 计算超额收益
            daily_benchmark_return = (1 + benchmark_return) ** (1/252) - 1
            excess_returns = returns - daily_benchmark_return

            # 计算跟踪误差（超额收益的标准差）
            tracking_error = excess_returns.std() * np.sqrt(252)

            if tracking_error == 0:
                return 0.0

            # 信息比率 = 年化超额收益 / 跟踪误差
            annualized_excess_return = excess_returns.mean() * 252
            information_ratio = annualized_excess_return / tracking_error

            return round(information_ratio, 4)

        except Exception as e:
            logger.warning(f"计算信息比率失败: {e}")
            return 0.0

    # ==================== 交易质量指标 ====================

    def calculate_average_holding_period(self) -> float:
        """计算平均持仓时间（天）
        
        Returns:
            平均持仓时间（天）

        """
        try:
            if not self.trades:
                return 0.0

            # 按股票分组，计算每次买卖的持仓时间
            holding_periods = []
            positions = {}  # {symbol: [(buy_date, shares, price), ...]}

            for trade in sorted(self.trades, key=lambda x: x.get("date", datetime.min)):
                symbol = trade.get("symbol", "default")
                action = trade.get("action", "").lower()
                shares = trade.get("shares", 0)
                date = trade.get("date")

                if not date:
                    continue

                if action == "buy":
                    if symbol not in positions:
                        positions[symbol] = []
                    positions[symbol].append((date, shares, trade.get("price", 0)))

                elif action == "sell" and symbol in positions:
                    remaining_shares = shares
                    while remaining_shares > 0 and positions[symbol]:
                        buy_date, buy_shares, _ = positions[symbol][0]

                        if buy_shares <= remaining_shares:
                            # 完全卖出这批持仓
                            holding_days = (date - buy_date).days
                            holding_periods.append(holding_days)
                            remaining_shares -= buy_shares
                            positions[symbol].pop(0)
                        else:
                            # 部分卖出
                            holding_days = (date - buy_date).days
                            holding_periods.append(holding_days)
                            positions[symbol][0] = (buy_date, buy_shares - remaining_shares, _)
                            remaining_shares = 0

            return round(np.mean(holding_periods), 2) if holding_periods else 0.0

        except Exception as e:
            logger.warning(f"计算平均持仓时间失败: {e}")
            return 0.0

    def calculate_trade_success_rate_by_holding_period(self) -> dict[str, float]:
        """计算按持仓时间分布的交易成功率
        
        Returns:
            不同持仓时间段的成功率字典

        """
        try:
            if not self.trades:
                return {}

            # 计算每笔交易的盈亏和持仓时间
            trade_results = []
            positions = {}  # {symbol: [(buy_date, shares, price), ...]}

            for trade in sorted(self.trades, key=lambda x: x.get("date", datetime.min)):
                symbol = trade.get("symbol", "default")
                action = trade.get("action", "").lower()
                shares = trade.get("shares", 0)
                price = trade.get("price", 0)
                date = trade.get("date")

                if not date:
                    continue

                if action == "buy":
                    if symbol not in positions:
                        positions[symbol] = []
                    positions[symbol].append((date, shares, price))

                elif action == "sell" and symbol in positions:
                    remaining_shares = shares
                    while remaining_shares > 0 and positions[symbol]:
                        buy_date, buy_shares, buy_price = positions[symbol][0]

                        if buy_shares <= remaining_shares:
                            # 完全卖出这批持仓
                            holding_days = (date - buy_date).days
                            profit = (price - buy_price) * buy_shares
                            trade_results.append({
                                "holding_days": holding_days,
                                "profit": profit,
                                "is_profitable": profit > 0,
                            })
                            remaining_shares -= buy_shares
                            positions[symbol].pop(0)
                        else:
                            # 部分卖出
                            holding_days = (date - buy_date).days
                            profit = (price - buy_price) * remaining_shares
                            trade_results.append({
                                "holding_days": holding_days,
                                "profit": profit,
                                "is_profitable": profit > 0,
                            })
                            positions[symbol][0] = (
                                buy_date,
                                buy_shares - remaining_shares,
                                buy_price,
                            )
                            remaining_shares = 0

            if not trade_results:
                return {}

            # 按持仓时间分组计算成功率
            df = pd.DataFrame(trade_results)

            # 定义时间段
            time_ranges = {
                "1-3天": (1, 3),
                "4-7天": (4, 7),
                "1-2周": (8, 14),
                "2-4周": (15, 28),
                "1-3个月": (29, 90),
                "3个月以上": (91, float("inf")),
            }

            success_rates = {}
            for range_name, (min_days, max_days) in time_ranges.items():
                mask = (df["holding_days"] >= min_days) & (df["holding_days"] <= max_days)
                subset = df[mask]

                if len(subset) > 0:
                    success_rate = subset["is_profitable"].mean()
                    success_rates[range_name] = round(success_rate, 4)

            return success_rates

        except Exception as e:
            logger.warning(f"计算交易成功率分布失败: {e}")
            return {}

    # ==================== 稳定性指标 ====================

    def calculate_return_stability_coefficient(self) -> dict[str, float]:
        """计算收益稳定性系数（月度和周度收益率的变异系数）
        
        Returns:
            包含月度和周度稳定性系数的字典

        """
        try:
            if self.portfolio_history.empty or "daily_return" not in self.portfolio_history.columns:
                return {"monthly": 0.0, "weekly": 0.0}

            df = self.portfolio_history.copy()
            df["date"] = pd.to_datetime(df["date"])
            df = df.set_index("date")

            # 计算月度收益率
            monthly_returns = df["daily_return"].resample("ME").apply(lambda x: (1 + x).prod() - 1)
            monthly_cv = (
                monthly_returns.std() / abs(monthly_returns.mean())
                if monthly_returns.mean() != 0 else 0
            )

            # 计算周度收益率
            weekly_returns = df["daily_return"].resample("W").apply(lambda x: (1 + x).prod() - 1)
            weekly_cv = (
                weekly_returns.std() / abs(weekly_returns.mean())
                if weekly_returns.mean() != 0 else 0
            )

            return {
                "monthly": round(monthly_cv, 4),
                "weekly": round(weekly_cv, 4),
            }

        except Exception as e:
            logger.warning(f"计算收益稳定性系数失败: {e}")
            return {"monthly": 0.0, "weekly": 0.0}

    def calculate_drawdown_recovery_time(self) -> float:
        """计算回撤恢复时间（从最大回撤恢复到前高的平均时间）
        
        Returns:
            平均恢复时间（天）

        """
        try:
            if self.portfolio_history.empty or "total_value" not in self.portfolio_history.columns:
                return 0.0

            values = self.portfolio_history["total_value"].values
            dates = pd.to_datetime(self.portfolio_history["date"]).values

            # 计算累计最高值
            cummax = np.maximum.accumulate(values)

            # 找到回撤期间
            drawdown = (values - cummax) / cummax

            recovery_times = []
            in_drawdown = False
            drawdown_start = None

            for i, dd in enumerate(drawdown):
                if dd < -0.01 and not in_drawdown:  # 开始回撤（超过1%）
                    in_drawdown = True
                    drawdown_start = i
                elif dd >= -0.001 and in_drawdown:  # 恢复到前高（容忍0.1%误差）
                    if drawdown_start is not None:
                        recovery_days = (
                            dates[i] - dates[drawdown_start]
                        ).astype("timedelta64[D]").astype(int)
                        recovery_times.append(recovery_days)
                    in_drawdown = False
                    drawdown_start = None

            return round(np.mean(recovery_times), 2) if recovery_times else 0.0

        except Exception as e:
            logger.warning(f"计算回撤恢复时间失败: {e}")
            return 0.0

    def calculate_consecutive_loss_analysis(self) -> dict[str, Any]:
        """计算连续亏损期分析
        
        Returns:
            包含最长连续亏损天数和金额的字典

        """
        try:
            if self.portfolio_history.empty or "daily_return" not in self.portfolio_history.columns:
                return {"max_consecutive_loss_days": 0, "max_consecutive_loss_amount": 0.0}

            returns = self.portfolio_history["daily_return"].fillna(0)
            values = self.portfolio_history["total_value"].values

            max_consecutive_days = 0
            max_consecutive_amount = 0.0
            current_consecutive_days = 0
            current_consecutive_amount = 0.0

            for i, ret in enumerate(returns):
                if ret < 0:  # 亏损日
                    current_consecutive_days += 1
                    if i > 0:
                        current_consecutive_amount += values[i-1] * abs(ret)
                else:  # 盈利日或平盘
                    if current_consecutive_days > max_consecutive_days:
                        max_consecutive_days = current_consecutive_days
                        max_consecutive_amount = current_consecutive_amount
                    current_consecutive_days = 0
                    current_consecutive_amount = 0.0

            # 检查最后一段连续亏损
            if current_consecutive_days > max_consecutive_days:
                max_consecutive_days = current_consecutive_days
                max_consecutive_amount = current_consecutive_amount

            return {
                "max_consecutive_loss_days": max_consecutive_days,
                "max_consecutive_loss_amount": round(max_consecutive_amount, 2),
            }

        except Exception as e:
            logger.warning(f"计算连续亏损期分析失败: {e}")
            return {"max_consecutive_loss_days": 0, "max_consecutive_loss_amount": 0.0}

    def calculate_return_distribution_stats(self) -> dict[str, float]:
        """计算收益分布的偏度和峰度
        
        Returns:
            包含偏度和峰度的字典

        """
        try:
            if self.portfolio_history.empty or "daily_return" not in self.portfolio_history.columns:
                return {"skewness": 0.0, "kurtosis": 0.0}

            returns = self.portfolio_history["daily_return"].dropna()

            if len(returns) < 3:
                return {"skewness": 0.0, "kurtosis": 0.0}

            skewness = stats.skew(returns)
            kurtosis = stats.kurtosis(returns)

            return {
                "skewness": round(skewness, 4),
                "kurtosis": round(kurtosis, 4),
            }

        except Exception as e:
            logger.warning(f"计算收益分布统计失败: {e}")
            return {"skewness": 0.0, "kurtosis": 0.0}

    # ==================== 市场适应性指标 ====================

    def calculate_market_correlation(self) -> float:
        """计算与市场指数的相关程度
        
        Returns:
            相关系数

        """
        try:
            if (self.portfolio_history.empty or self.benchmark_data is None or
                "daily_return" not in self.portfolio_history.columns):
                return 0.0

            # 对齐日期并计算相关性
            portfolio_returns = self.portfolio_history.set_index("date")["daily_return"]
            benchmark_returns = (
                self.benchmark_data.set_index("date")["daily_return"]
                if "daily_return" in self.benchmark_data.columns else None
            )

            if benchmark_returns is None:
                return 0.0

            # 找到共同日期
            common_dates = portfolio_returns.index.intersection(benchmark_returns.index)
            if len(common_dates) < 10:  # 至少需要10个数据点
                return 0.0

            port_aligned = portfolio_returns.loc[common_dates].dropna()
            bench_aligned = benchmark_returns.loc[common_dates].dropna()

            correlation = port_aligned.corr(bench_aligned)
            return round(correlation, 4) if not np.isnan(correlation) else 0.0

        except Exception as e:
            logger.warning(f"计算市场相关性失败: {e}")
            return 0.0

    def calculate_volatility_comparison(self) -> dict[str, float]:
        """计算策略波动率与市场波动率的对比
        
        Returns:
            包含策略波动率、市场波动率和比值的字典

        """
        try:
            if (self.portfolio_history.empty or
                "daily_return" not in self.portfolio_history.columns):
                return {
                    "strategy_volatility": 0.0,
                    "market_volatility": 0.0,
                    "volatility_ratio": 0.0,
                }

            # 计算策略波动率
            strategy_returns = self.portfolio_history["daily_return"].dropna()
            strategy_vol = strategy_returns.std() * np.sqrt(252)

            # 计算市场波动率
            market_vol = 0.0
            if self.benchmark_data is not None and "daily_return" in self.benchmark_data.columns:
                market_returns = self.benchmark_data["daily_return"].dropna()
                market_vol = market_returns.std() * np.sqrt(252)

            volatility_ratio = strategy_vol / market_vol if market_vol != 0 else 0.0

            return {
                "strategy_volatility": round(strategy_vol, 4),
                "market_volatility": round(market_vol, 4),
                "volatility_ratio": round(volatility_ratio, 4),
            }

        except Exception as e:
            logger.warning(f"计算波动率对比失败: {e}")
            return {"strategy_volatility": 0.0, "market_volatility": 0.0, "volatility_ratio": 0.0}

    # ==================== 综合计算方法 ====================

    def calculate_all_advanced_metrics(self) -> dict[str, Any]:
        """计算所有高级指标
        
        Returns:
            包含所有指标的字典

        """
        try:
            metrics = {}

            # 风险调整收益指标
            metrics["information_ratio"] = self.calculate_information_ratio()

            # 交易质量指标
            metrics["average_holding_period"] = self.calculate_average_holding_period()
            metrics["trade_success_rate_by_holding_period"] = (
                self.calculate_trade_success_rate_by_holding_period()
            )

            # 稳定性指标
            metrics["return_stability_coefficient"] = self.calculate_return_stability_coefficient()
            metrics["drawdown_recovery_time"] = self.calculate_drawdown_recovery_time()
            metrics["consecutive_loss_analysis"] = self.calculate_consecutive_loss_analysis()
            metrics["return_distribution_stats"] = self.calculate_return_distribution_stats()

            # 市场适应性指标
            metrics["market_correlation"] = self.calculate_market_correlation()
            metrics["volatility_comparison"] = self.calculate_volatility_comparison()

            return metrics

        except Exception as e:
            logger.error(f"计算高级指标失败: {e}")
            return {}
