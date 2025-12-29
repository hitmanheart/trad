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
from typing import Any, cast

import numpy as np
import pandas as pd
from scipy import stats

logger = logging.getLogger(__name__)


class AdvancedMetricsCalculator:
    """高级指标计算器"""

    def __init__(
        self,
        portfolio_history: pd.DataFrame,
        trades: pd.DataFrame | list[dict[str, Any]] | None,
        benchmark_data: pd.DataFrame | None = None,
    ):
        """初始化高级指标计算器

        Args:
            portfolio_history: 投资组合历史数据，包含date, total_value等字段
            trades: 交易记录列表，包含date, action, price, shares等字段
            benchmark_data: 基准数据（可选），用于相关性分析

        """
        self.portfolio_history = (
            portfolio_history.copy() if not portfolio_history.empty else pd.DataFrame()
        )
        self.trades: list[dict[str, Any]]
        if trades is None:
            self.trades = []
        elif isinstance(trades, pd.DataFrame):
            self.trades = cast(list[dict[str, Any]], trades.to_dict("records"))
        else:
            self.trades = trades.copy()
        self.benchmark_data = benchmark_data.copy() if benchmark_data is not None else None

        # 预处理数据
        self._preprocess_data()

    @staticmethod
    def _to_float_series(series: pd.Series | pd.DataFrame) -> pd.Series:
        """将任意 dtype 的序列安全收敛为 float 序列（用于数值运算，避免 object/date 混入）。"""
        if isinstance(series, pd.DataFrame):
            if series.shape[1] == 0:
                return pd.Series(dtype=float)
            series = series.iloc[:, 0]
        numeric = pd.to_numeric(series, errors="coerce")
        numeric = numeric.replace([np.inf, -np.inf], np.nan).dropna()
        return numeric.astype(float)

    def _preprocess_data(self) -> None:
        """预处理数据，计算收益率等基础指标"""
        if not self.portfolio_history.empty:
            # 确保日期列存在且为datetime类型
            if "date" in self.portfolio_history.columns:
                self.portfolio_history["date"] = pd.to_datetime(self.portfolio_history["date"])
                self.portfolio_history = self.portfolio_history.sort_values("date")

            # 计算日收益率
            if "total_value" in self.portfolio_history.columns:
                self.portfolio_history["daily_return"] = self.portfolio_history[
                    "total_value"
                ].pct_change(fill_method=None)
                self.portfolio_history["cumulative_return"] = (
                    self.portfolio_history["total_value"]
                    / self.portfolio_history["total_value"].iloc[0]
                    - 1
                )

        # 预处理交易数据
        if self.trades:
            for trade in self.trades:
                if "date" in trade:
                    trade["date"] = pd.to_datetime(trade["date"])

    # ==================== 风险调整收益指标 ====================

    def _get_daily_returns(self) -> pd.Series:
        if self.portfolio_history.empty or "daily_return" not in self.portfolio_history.columns:
            return pd.Series(dtype=float)
        returns = self.portfolio_history["daily_return"].replace([np.inf, -np.inf], np.nan).dropna()
        return returns.astype(float)

    def calculate_sharpe_ratio(self, risk_free_rate: float = 0.03) -> float:
        """计算夏普比率（年化）"""
        try:
            returns = self._get_daily_returns()
            if len(returns) < 2:
                return 0.0
            daily_rf = (1 + risk_free_rate) ** (1 / 252) - 1
            excess = returns - daily_rf
            std = excess.std(ddof=0)
            if std == 0 or np.isnan(std):
                return 0.0
            return float((excess.mean() / std) * np.sqrt(252))
        except Exception as e:
            logger.warning(f"计算夏普比率失败: {e}")
            return 0.0

    def calculate_sortino_ratio(self, risk_free_rate: float = 0.03) -> float:
        """计算索提诺比率（年化）"""
        try:
            returns = self._get_daily_returns()
            if len(returns) < 2:
                return 0.0
            daily_rf = (1 + risk_free_rate) ** (1 / 252) - 1
            excess = returns - daily_rf
            downside = excess.where(excess < 0, 0.0)
            downside_std = downside.std(ddof=0)
            if downside_std == 0 or np.isnan(downside_std):
                return 0.0
            return float((excess.mean() / downside_std) * np.sqrt(252))
        except Exception as e:
            logger.warning(f"计算索提诺比率失败: {e}")
            return 0.0

    def calculate_max_drawdown(self) -> float:
        """计算最大回撤（负值或 0）"""
        try:
            if self.portfolio_history.empty or "total_value" not in self.portfolio_history.columns:
                return 0.0
            values = (
                self.portfolio_history["total_value"].replace([np.inf, -np.inf], np.nan).dropna()
            )
            if len(values) < 2:
                return 0.0
            running_max = values.cummax()
            drawdown = (values / running_max) - 1.0
            return float(drawdown.min())
        except Exception as e:
            logger.warning(f"计算最大回撤失败: {e}")
            return 0.0

    def calculate_calmar_ratio(self) -> float | None:
        """计算 Calmar 比率（年化收益 / 最大回撤幅度）"""
        try:
            returns = self._get_daily_returns()
            if len(returns) < 2:
                return None
            annual_return = returns.mean() * 252
            max_dd = self.calculate_max_drawdown()
            dd_mag = abs(max_dd)
            if dd_mag == 0:
                return None
            return float(annual_return / dd_mag)
        except Exception as e:
            logger.warning(f"计算Calmar比率失败: {e}")
            return None

    def calculate_var(self, confidence_level: float = 0.95) -> float:
        """计算 VaR（按日收益率分位数）"""
        if not isinstance(confidence_level, (int, float)) or not (0 < float(confidence_level) < 1):
            raise ValueError("confidence_level must be between 0 and 1")
        try:
            returns = self._get_daily_returns()
            if len(returns) == 0:
                return 0.0
            q = 1.0 - float(confidence_level)
            return float(returns.quantile(q))
        except Exception as e:
            logger.warning(f"计算VaR失败: {e}")
            return 0.0

    def calculate_cvar(self, confidence_level: float = 0.95) -> float:
        """计算 CVaR（尾部条件期望）"""
        if not isinstance(confidence_level, (int, float)) or not (0 < float(confidence_level) < 1):
            raise ValueError("confidence_level must be between 0 and 1")
        try:
            returns = self._get_daily_returns()
            if len(returns) == 0:
                return 0.0
            var = self.calculate_var(confidence_level=confidence_level)
            tail = returns[returns <= var]
            if len(tail) == 0:
                return float(var)
            return float(tail.mean())
        except Exception as e:
            logger.warning(f"计算CVaR失败: {e}")
            return 0.0

    def calculate_beta(self) -> float:
        """计算 Beta（相对基准）"""
        try:
            if self.benchmark_data is None or self.benchmark_data.empty:
                return 0.0
            if "daily_return" not in self.benchmark_data.columns:
                return 0.0
            returns = self._get_daily_returns()
            if len(returns) < 2:
                return 0.0
            if "date" in self.portfolio_history.columns and "date" in self.benchmark_data.columns:
                merged = pd.merge(
                    self.portfolio_history[["date", "daily_return"]],
                    self.benchmark_data[["date", "daily_return"]],
                    on="date",
                    how="inner",
                    suffixes=("_p", "_b"),
                ).dropna()
                pr = merged["daily_return_p"].astype(float)
                br = merged["daily_return_b"].astype(float)
            else:
                br = (
                    self.benchmark_data["daily_return"]
                    .replace([np.inf, -np.inf], np.nan)
                    .dropna()
                    .astype(float)
                )
                pr = returns.reindex(br.index).dropna()

            if len(pr) < 2 or len(br) < 2:
                return 0.0

            cov = np.cov(pr, br, ddof=0)[0, 1]
            var = float(np.var(br, ddof=0))
            if var == 0 or np.isnan(var):
                return 0.0
            return float(cov / var)
        except Exception as e:
            logger.warning(f"计算Beta失败: {e}")
            return 0.0

    def calculate_alpha(self, risk_free_rate: float = 0.03) -> float:
        """计算 Alpha（CAPM 口径，年化）"""
        try:
            beta = self.calculate_beta()
            returns = self._get_daily_returns()
            if len(returns) < 2:
                return 0.0
            portfolio_annual = returns.mean() * 252
            if (
                self.benchmark_data is None
                or self.benchmark_data.empty
                or "daily_return" not in self.benchmark_data.columns
            ):
                benchmark_annual = 0.0
            else:
                benchmark_annual = (
                    self.benchmark_data["daily_return"]
                    .replace([np.inf, -np.inf], np.nan)
                    .dropna()
                    .astype(float)
                    .mean()
                    * 252
                )
            rf = float(risk_free_rate)
            return float(portfolio_annual - (rf + beta * (benchmark_annual - rf)))
        except Exception as e:
            logger.warning(f"计算Alpha失败: {e}")
            return 0.0

    def calculate_treynor_ratio(self, risk_free_rate: float = 0.03) -> float | None:
        """计算 Treynor Ratio（年化超额收益 / Beta）"""
        try:
            beta = self.calculate_beta()
            if beta == 0:
                return None
            returns = self._get_daily_returns()
            if len(returns) < 2:
                return None
            portfolio_annual = returns.mean() * 252
            return float((portfolio_annual - float(risk_free_rate)) / beta)
        except Exception as e:
            logger.warning(f"计算Treynor比率失败: {e}")
            return None

    def calculate_win_rate(self) -> float:
        """计算胜率（以日收益为近似口径）"""
        try:
            returns = self._get_daily_returns()
            if len(returns) == 0:
                return 0.0
            return float((returns > 0).mean())
        except Exception as e:
            logger.warning(f"计算胜率失败: {e}")
            return 0.0

    def calculate_profit_factor(self) -> float | None:
        """计算 Profit Factor（正收益总和 / 负收益绝对值总和）"""
        try:
            returns = self._get_daily_returns()
            if len(returns) == 0:
                return None
            gains = returns[returns > 0].sum()
            losses = -returns[returns < 0].sum()
            if losses == 0:
                return None
            return float(gains / losses)
        except Exception as e:
            logger.warning(f"计算Profit Factor失败: {e}")
            return None

    def calculate_average_trade_return(self) -> float:
        """计算平均收益（以日收益为近似口径）"""
        try:
            returns = self._get_daily_returns()
            if len(returns) == 0:
                return 0.0
            return float(returns.mean())
        except Exception as e:
            logger.warning(f"计算平均收益失败: {e}")
            return 0.0

    def calculate_trade_frequency(self) -> float:
        """计算交易频率（年化：每年交易次数）"""
        try:
            if not self.trades or self.portfolio_history.empty:
                return 0.0
            # trades 为 list[dict]
            trade_dates = [t.get("date") for t in self.trades if t.get("date") is not None]
            if not trade_dates:
                return 0.0
            start = (
                self.portfolio_history["date"].min()
                if "date" in self.portfolio_history.columns
                else None
            )
            end = (
                self.portfolio_history["date"].max()
                if "date" in self.portfolio_history.columns
                else None
            )
            if start is None or end is None:
                days = max(len(self.portfolio_history), 1)
            else:
                days = max((end - start).days + 1, 1)
            trades_per_day = len(trade_dates) / days
            return float(trades_per_day * 252)
        except Exception as e:
            logger.warning(f"计算交易频率失败: {e}")
            return 0.0

    def calculate_portfolio_turnover(self) -> float | None:
        """计算组合换手率（近似：交易额 / 平均资产）"""
        try:
            if (
                not self.trades
                or self.portfolio_history.empty
                or "total_value" not in self.portfolio_history.columns
            ):
                return None
            trade_values = []
            for t in self.trades:
                qty = t.get("quantity") or t.get("shares") or 0
                price = t.get("price") or 0
                try:
                    trade_values.append(abs(float(qty) * float(price)))
                except Exception:
                    continue
            if not trade_values:
                return None
            avg_value: float = float(
                self.portfolio_history["total_value"]
                .replace([np.inf, -np.inf], np.nan)
                .dropna()
                .astype(float)
                .mean()
            )
            if avg_value == 0 or np.isnan(avg_value):
                return None
            return float(sum(trade_values) / avg_value)
        except Exception as e:
            logger.warning(f"计算换手率失败: {e}")
            return None

    def calculate_stability_metrics(self) -> dict[str, float]:
        """计算稳定性指标（返回稳定性字典）"""
        try:
            returns = self._get_daily_returns()
            if len(returns) < 2:
                return {"return_stability": 0.0, "volatility_stability": 0.0}
            mean = returns.mean()
            std = returns.std(ddof=0)
            # return_stability: 越接近 1 越稳定
            cv = abs(std / (mean + 1e-12))
            return_stability = float(1.0 / (1.0 + cv))
            # volatility_stability: 用滚动波动率的变异系数近似
            rolling_vol = returns.rolling(window=30, min_periods=5).std(ddof=0).dropna()
            if len(rolling_vol) < 2:
                volatility_stability = 0.0
            else:
                vol_cv = float(rolling_vol.std(ddof=0) / (rolling_vol.mean() + 1e-12))
                volatility_stability = float(1.0 / (1.0 + abs(vol_cv)))
            return {
                "return_stability": return_stability,
                "volatility_stability": volatility_stability,
            }
        except Exception as e:
            logger.warning(f"计算稳定性指标失败: {e}")
            return {"return_stability": 0.0, "volatility_stability": 0.0}

    def calculate_downside_deviation(self, mar: float = 0.0) -> float:
        """计算下行偏差（Downside Deviation）"""
        try:
            returns = self._get_daily_returns()
            if len(returns) == 0:
                return 0.0
            downside = (returns - mar).where(returns < mar, 0.0)
            return float(downside.std(ddof=0))
        except Exception as e:
            logger.warning(f"计算下行偏差失败: {e}")
            return 0.0

    def calculate_upside_capture(self) -> float | None:
        """计算上行捕获率（与基准在上涨期的相对表现）"""
        try:
            if self.benchmark_data is None or self.benchmark_data.empty:
                return None
            if (
                "date" not in self.portfolio_history.columns
                or "date" not in self.benchmark_data.columns
            ):
                return None
            if (
                "daily_return" not in self.portfolio_history.columns
                or "daily_return" not in self.benchmark_data.columns
            ):
                return None
            merged = pd.merge(
                self.portfolio_history[["date", "daily_return"]],
                self.benchmark_data[["date", "daily_return"]],
                on="date",
                how="inner",
                suffixes=("_p", "_b"),
            ).dropna()
            up = merged[merged["daily_return_b"] > 0]
            if up.empty:
                return None
            port = self._to_float_series(up["daily_return_p"])
            bench = self._to_float_series(up["daily_return_b"])
            if port.empty or bench.empty:
                return None
            port_total = float(np.prod(1.0 + port.to_numpy(dtype=float)) - 1.0)
            bench_total = float(np.prod(1.0 + bench.to_numpy(dtype=float)) - 1.0)
            if bench_total == 0:
                return None
            return float(port_total / bench_total)
        except Exception as e:
            logger.warning(f"计算上行捕获率失败: {e}")
            return None

    def calculate_downside_capture(self) -> float | None:
        """计算下行捕获率（与基准在下跌期的相对表现，返回正值）"""
        try:
            if self.benchmark_data is None or self.benchmark_data.empty:
                return None
            if (
                "date" not in self.portfolio_history.columns
                or "date" not in self.benchmark_data.columns
            ):
                return None
            if (
                "daily_return" not in self.portfolio_history.columns
                or "daily_return" not in self.benchmark_data.columns
            ):
                return None
            merged = pd.merge(
                self.portfolio_history[["date", "daily_return"]],
                self.benchmark_data[["date", "daily_return"]],
                on="date",
                how="inner",
                suffixes=("_p", "_b"),
            ).dropna()
            down = merged[merged["daily_return_b"] < 0]
            if down.empty:
                return None
            port = self._to_float_series(down["daily_return_p"])
            bench = self._to_float_series(down["daily_return_b"])
            if port.empty or bench.empty:
                return None
            port_total = float(np.prod(1.0 + port.to_numpy(dtype=float)) - 1.0)
            bench_total = float(np.prod(1.0 + bench.to_numpy(dtype=float)) - 1.0)
            if bench_total == 0:
                return None
            return float(abs(port_total) / abs(bench_total))
        except Exception as e:
            logger.warning(f"计算下行捕获率失败: {e}")
            return None

    def calculate_all_metrics(self) -> dict[str, Any]:
        """计算测试关心的一组核心指标（面向回测/展示的最小集合）"""
        metrics: dict[str, Any] = {}
        metrics["sharpe_ratio"] = self.calculate_sharpe_ratio()
        metrics["sortino_ratio"] = self.calculate_sortino_ratio()
        metrics["max_drawdown"] = self.calculate_max_drawdown()
        metrics["var_95"] = self.calculate_var(confidence_level=0.95)
        metrics["cvar_95"] = self.calculate_cvar(confidence_level=0.95)
        metrics["beta"] = self.calculate_beta()
        metrics["alpha"] = self.calculate_alpha()
        return metrics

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
            daily_benchmark_return = (1 + benchmark_return) ** (1 / 252) - 1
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
            holding_periods: list[int] = []
            positions: dict[str, list[tuple[pd.Timestamp, float, float]]] = {}

            for trade in sorted(self.trades, key=lambda x: x.get("date", datetime.min)):
                symbol = trade.get("symbol", "default")
                action = trade.get("action", "").lower()
                shares = float(trade.get("shares", 0) or 0.0)
                date = trade.get("date")
                if not isinstance(date, pd.Timestamp):
                    continue

                if action == "buy":
                    if symbol not in positions:
                        positions[symbol] = []
                    positions[symbol].append((date, shares, float(trade.get("price", 0) or 0.0)))

                elif action == "sell" and symbol in positions:
                    remaining_shares = shares
                    while remaining_shares > 0 and positions[symbol]:
                        buy_date, buy_shares, _ = positions[symbol][0]

                        if buy_shares <= remaining_shares:
                            # 完全卖出这批持仓
                            holding_days = int((date - buy_date).days)
                            holding_periods.append(holding_days)
                            remaining_shares -= buy_shares
                            positions[symbol].pop(0)
                        else:
                            # 部分卖出
                            holding_days = int((date - buy_date).days)
                            holding_periods.append(holding_days)
                            positions[symbol][0] = (buy_date, buy_shares - remaining_shares, _)
                            remaining_shares = 0

            return round(float(np.mean(holding_periods)), 2) if holding_periods else 0.0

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
            trade_results: list[dict[str, Any]] = []
            positions: dict[str, list[tuple[pd.Timestamp, float, float]]] = {}

            for trade in sorted(self.trades, key=lambda x: x.get("date", datetime.min)):
                symbol = trade.get("symbol", "default")
                action = trade.get("action", "").lower()
                shares = float(trade.get("shares", 0) or 0.0)
                price = float(trade.get("price", 0) or 0.0)
                date = trade.get("date")
                if not isinstance(date, pd.Timestamp):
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
                            holding_days = int((date - buy_date).days)
                            profit = (price - buy_price) * buy_shares
                            trade_results.append(
                                {
                                    "holding_days": holding_days,
                                    "profit": profit,
                                    "is_profitable": profit > 0,
                                }
                            )
                            remaining_shares -= buy_shares
                            positions[symbol].pop(0)
                        else:
                            # 部分卖出
                            holding_days = (date - buy_date).days
                            profit = (price - buy_price) * remaining_shares
                            trade_results.append(
                                {
                                    "holding_days": holding_days,
                                    "profit": profit,
                                    "is_profitable": profit > 0,
                                }
                            )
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
            monthly_returns = self._to_float_series(monthly_returns)
            monthly_mean = float(monthly_returns.mean()) if not monthly_returns.empty else 0.0
            monthly_std = float(monthly_returns.std(ddof=0)) if len(monthly_returns) > 1 else 0.0
            monthly_cv = monthly_std / abs(monthly_mean) if monthly_mean != 0 else 0.0

            # 计算周度收益率
            weekly_returns = df["daily_return"].resample("W").apply(lambda x: (1 + x).prod() - 1)
            weekly_returns = self._to_float_series(weekly_returns)
            weekly_mean = float(weekly_returns.mean()) if not weekly_returns.empty else 0.0
            weekly_std = float(weekly_returns.std(ddof=0)) if len(weekly_returns) > 1 else 0.0
            weekly_cv = weekly_std / abs(weekly_mean) if weekly_mean != 0 else 0.0

            return {"monthly": round(float(monthly_cv), 4), "weekly": round(float(weekly_cv), 4)}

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
                            (dates[i] - dates[drawdown_start]).astype("timedelta64[D]").astype(int)
                        )
                        recovery_times.append(recovery_days)
                    in_drawdown = False
                    drawdown_start = None

            return round(float(np.mean(recovery_times)), 2) if recovery_times else 0.0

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
                        current_consecutive_amount += values[i - 1] * abs(ret)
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
            if (
                self.portfolio_history.empty
                or self.benchmark_data is None
                or "daily_return" not in self.portfolio_history.columns
            ):
                return 0.0

            # 对齐日期并计算相关性
            portfolio_returns = self.portfolio_history.set_index("date")["daily_return"]
            benchmark_returns = (
                self.benchmark_data.set_index("date")["daily_return"]
                if "daily_return" in self.benchmark_data.columns
                else None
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
            if self.portfolio_history.empty or "daily_return" not in self.portfolio_history.columns:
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
            metrics: dict[str, Any] = {}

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
