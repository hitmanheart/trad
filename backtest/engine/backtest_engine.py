import concurrent.futures
import os
import threading

from datetime import datetime
from typing import Any, Dict, List, Optional

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# 调整导入路径以适应新的目录结构
# 移除无效的顶层导入，使用延迟加载避免循环依赖和导入错误
# from strategies.strategy_evaluator_selector import StrategyEvaluator
# from strategies.risk_manager_strategy import RiskManager
from backtest.utils.logger import Logger

logger = Logger("backtest_engine")
from backtest.configs.config_loader import BacktestConfigLoader  # 导入配置加载器
from backtest.data.data_manager import BacktestDataManager  # 使用新的数据管理器

# 线程本地存储，用于多线程回测
thread_local = threading.local()


class BacktestEngine:
    """
    回测引擎类，用于评估交易策略的历史表现
    功能包括：向量化回测、多线程处理、优化的数据加载和预处理
    """

    def __init__(self, config_loader=None, data_manager=None):
        # 兼容多种初始化方式
        if config_loader is None:
            self.config_loader = BacktestConfigLoader()
            self.config = self.config_loader.load_config()
        else:
            self.config_loader = config_loader
            self.config = config_loader.config if hasattr(config_loader, "config") else config_loader.load_config()

        if self.config is None:
            logger.error("配置加载失败，使用默认参数")
            self.initial_capital = 100000.0
            self.max_workers = 4
            self.commission_rate = 0.00015
            self.slippage_rate = 0.0002
            self.cache_data = True
        else:
            backtest_config = self.config.get("backtest", {})
            self.initial_capital = backtest_config.get("initial_capital", 100000.0)
            self.max_workers = backtest_config.get("max_workers", 4)
            self.commission_rate = backtest_config.get("commission_rate", 0.00015)
            self.slippage_rate = backtest_config.get("slippage_rate", 0.0002)
            self.cache_data = backtest_config.get("cache_data", True)

        # 初始化数据管理器
        if data_manager is None:
            self.data_manager = BacktestDataManager(cache_dir="backtest/data/cache")
        else:
            self.data_manager = data_manager

        # 初始化其他组件（延迟加载，避免循环导入）
        self.risk_manager = None
        self.strategy_evaluator = None
        self.results = {}
        self.metrics = {}
        self.data_cache = {}  # 数据缓存
        self.lock = threading.Lock()  # 线程锁，用于保护共享资源

    def _ensure_components_loaded(self):
        """确保所有组件已加载"""
        if self.risk_manager is None:
            try:
                from strategies.risk.manager import RiskManager

                self.risk_manager = RiskManager(self.config)
            except ImportError:
                try:
                    from strategies.risk_manager_strategy import RiskManager  # 兼容旧路径

                    self.risk_manager = RiskManager()
                except ImportError:
                    self.risk_manager = None
                    logger.warning("无法加载RiskManager，风险管理功能不可用")

        if self.strategy_evaluator is None:
            try:
                from strategies.strategy_evaluator_selector import StrategyEvaluator

                self.strategy_evaluator = StrategyEvaluator()
            except ImportError:
                logger.warning("无法加载策略评估器，某些功能可能不可用")

    def _create_strategy_from_config(self, config: Dict):
        """根据配置创建策略实例"""
        try:
            strategy_config = config.get("strategy", {})
            strategy_name = strategy_config.get("name", "default_strategy")

            # 创建一个简单的默认策略
            class DefaultStrategy:
                def __init__(self, params=None):
                    self.params = params or {}

                def generate_signals(self, data):
                    """生成简单的移动平均策略信号"""
                    if len(data) < 20:
                        return pd.Series(0, index=data.index)

                    short_ma = data["close"].rolling(window=5).mean()
                    long_ma = data["close"].rolling(window=20).mean()

                    signals = pd.Series(0, index=data.index)
                    signals[short_ma > long_ma] = 1  # 买入信号
                    signals[short_ma <= long_ma] = -1  # 卖出信号

                    return signals

            return DefaultStrategy(strategy_config.get("parameters", {}))

        except Exception as e:
            logger.error(f"创建策略失败: {e}")

            # 返回一个最基础的买入持有策略
            class BuyHoldStrategy:
                def generate_signals(self, data):
                    return pd.Series(1, index=data.index)

            return BuyHoldStrategy()

    def load_data(
        self,
        symbol: str,
        start_date: str = None,
        end_date: str = None,
        data_source: str = "csv",
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        """
        加载并预处理数据

        Args:
            symbol: 标的符号
            start_date: 开始日期，默认为配置中的开始日期
            end_date: 结束日期，默认为配置中的结束日期
            data_source: 数据来源
            force_refresh: 是否强制刷新缓存

        Returns:
            处理后的DataFrame
        """
        # 使用配置中的日期如果没有提供
        if start_date is None and self.config and "backtest" in self.config:
            start_date = self.config["backtest"].get("start_date")
        if end_date is None and self.config and "backtest" in self.config:
            end_date = self.config["backtest"].get("end_date")

        logger.info(f"加载数据: {symbol}, 日期范围: {start_date} 至 {end_date}")

        # 使用数据管理器加载数据
        try:
            data = self.data_manager.get_data(
                symbol=symbol, start_date=start_date, end_date=end_date, use_cache=True, force_refresh=force_refresh
            )
        except Exception as e:
            logger.error(f"加载数据失败: {e}")
            return pd.DataFrame()

        return data

    def _preprocess_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        数据预处理

        Args:
            data: 原始数据

        Returns:
            预处理后的数据
        """
        if data is None or len(data) == 0:
            return data if data is not None else pd.DataFrame()

        # 确保索引是日期类型（尽量避免重复处理与KeyError）
        try:
            if not pd.api.types.is_datetime64_any_dtype(data.index):
                # 优先使用显式的 'date' 列
                if "date" in data.columns:
                    # 如果是字符串或对象类型则转为datetime
                    if not pd.api.types.is_datetime64_any_dtype(data["date"]):
                        data["date"] = pd.to_datetime(data["date"], errors="coerce")
                    # 丢弃无法解析的行
                    data = data.loc[data["date"].notna()].copy()
                    data.set_index("date", inplace=True)
                else:
                    # 回退：尝试寻找可能的日期列
                    candidate_cols = [
                        c for c in data.columns
                        if any(k in c.lower() for k in ["date", "日期", "time", "datetime"])
                    ]
                    if candidate_cols:
                        cand = candidate_cols[0]
                        if not pd.api.types.is_datetime64_any_dtype(data[cand]):
                            data[cand] = pd.to_datetime(data[cand], errors="coerce")
                        data = data.loc[data[cand].notna()].copy()
                        data.set_index(cand, inplace=True)
                    else:
                        # 再回退：尝试把现有索引解析成日期
                        try:
                            new_index = pd.to_datetime(data.index, errors="coerce")
                            if new_index.notna().all():
                                data.index = new_index
                            else:
                                logger.warn(
                                    "数据缺少可识别的日期列且索引无法完全解析为日期，保持原样以避免数据损坏"
                                )
                        except Exception:
                            logger.warn("数据索引日期解析失败，保持原样")
        except Exception as e:
            logger.error(f"预处理阶段设置日期索引失败: {e}")

        # 排序数据（若索引可排序）
        try:
            data.sort_index(inplace=True)
        except Exception:
            pass

        # 填充缺失值
        try:
            data.ffill(inplace=True)
            data.bfill(inplace=True)
        except Exception:
            pass

        # 计算常用技术指标（在必要列存在时进行）
        try:
            if all(col in data.columns for col in ["close"]):
                data["returns"] = data["close"].pct_change()
                # 波动率需要returns滚动窗口
                data["volatility"] = data["returns"].rolling(window=20).std() * np.sqrt(252)
        except Exception as e:
            logger.warn(f"计算技术指标失败: {e}")

        return data

    def run_backtest(
        self,
        strategy_or_config,
        data: pd.DataFrame = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        commission: float = None,
        slippage: float = None,
    ) -> Dict:
        """
        运行回测 (向量化优化版本)

        Args:
            strategy_or_config: 策略对象或配置字典
            data: 回测数据（可选，将根据配置加载）
            start_date: 开始日期
            end_date: 结束日期
            commission: 交易佣金率
            slippage: 滑点率

        Returns:
            回测结果字典
        """
        self._ensure_components_loaded()

        # 支持直接传入配置而非策略对象
        if isinstance(strategy_or_config, dict):
            config = strategy_or_config
            # 从配置创建默认策略
            strategy = self._create_strategy_from_config(config)
            logger.info(f"从配置创建策略: {config.get('strategy', {}).get('name', 'default')}")
        else:
            strategy = strategy_or_config
            config = self.config
            logger.info(f"使用策略对象: {strategy.__class__.__name__}")

        # 如果没有提供数据，从配置加载
        if data is None:
            symbol = config.get("symbol", "000001.SZ")  # 默认符号
            data = self.load_data(
                symbol=symbol,
                start_date=start_date or config.get("backtest", {}).get("start_date"),
                end_date=end_date or config.get("backtest", {}).get("end_date"),
            )
            if data.empty:
                raise ValueError(f"无法加载数据: {symbol}")

        # 使用配置中的佣金和滑点如果没有提供
        if commission is None:
            commission = self.commission_rate if hasattr(self, "commission_rate") else 0.00015
        if slippage is None:
            slippage = self.slippage_rate if hasattr(self, "slippage_rate") else 0.0002

        # 筛选日期范围
        if start_date and end_date:
            data = data[(data.index >= start_date) & (data.index <= end_date)]
        elif start_date:
            data = data[data.index >= start_date]
        elif end_date:
            data = data[data.index <= end_date]

        # 向量化生成所有信号
        try:
            signals = strategy.generate_signals(data)  # 假设策略已实现向量化信号生成
        except Exception as e:
            logger.error(f"策略信号生成失败: {e}")
            # 创建默认的买入持有信号
            signals = pd.Series(1, index=data.index)

        # 初始化回测参数
        portfolio_value = np.zeros(len(data) + 1)
        portfolio_value[0] = self.initial_capital
        position = 0
        cash = self.initial_capital
        trades = []

        # 使用向量化操作识别交易信号
        buy_signals = (signals == 1) & (np.roll(signals, 1) != 1)  # 避免连续买入
        sell_signals = (signals == -1) & (np.roll(signals, 1) != -1)  # 避免连续卖出

        # 执行交易 (向量化优化)
        # 1. 找出所有买入和卖出点
        buy_indices = np.where(buy_signals)[0]
        sell_indices = np.where(sell_signals)[0]

        # 2. 匹配买入和卖出点
        matched_trades = []
        buy_ptr = 0
        sell_ptr = 0

        while buy_ptr < len(buy_indices) and sell_ptr < len(sell_indices):
            buy_idx = buy_indices[buy_ptr]
            sell_idx = sell_indices[sell_ptr]

            if buy_idx < sell_idx:
                # 有效的买入卖出对
                matched_trades.append((buy_idx, sell_idx))
                buy_ptr += 1
                sell_ptr += 1
            elif sell_ptr < len(sell_indices) - 1:
                # 跳过无效的卖出信号
                sell_ptr += 1
            else:
                # 没有更多有效的卖出信号
                break

        # 3. 计算交易结果
        for buy_idx, sell_idx in matched_trades:
            buy_date = data.index[buy_idx]
            sell_date = data.index[sell_idx]
            buy_price = data["close"].iloc[buy_idx] * (1 + slippage)
            sell_price = data["close"].iloc[sell_idx] * (1 - slippage)

            # 计算交易量
            shares = cash / buy_price
            buy_commission = shares * buy_price * commission
            sell_commission = shares * sell_price * commission

            # 计算利润
            profit = (shares * sell_price - sell_commission) - (shares * buy_price + buy_commission)

            # 更新现金
            cash = cash - shares * buy_price - buy_commission + shares * sell_price - sell_commission

            # 记录交易
            trades.append(
                {
                    "date": buy_date,
                    "type": "buy",
                    "price": buy_price,
                    "shares": shares,
                    "cost": shares * buy_price + buy_commission,
                }
            )

            trades.append(
                {
                    "date": sell_date,
                    "type": "sell",
                    "price": sell_price,
                    "shares": shares,
                    "revenue": shares * sell_price - sell_commission,
                    "profit": profit,
                }
            )

        # 4. 计算投资组合价值曲线
        for i in range(len(data)):
            current_price = data["close"].iloc[i]
            # 检查是否在最后一次买入后没有卖出
            last_buy = next((t for t in reversed(trades) if t["type"] == "buy"), None)

            if last_buy and not any(t["type"] == "sell" and t["date"] > last_buy["date"] for t in trades):
                # 未平仓
                position = last_buy["shares"]
            else:
                position = 0

            portfolio_value[i + 1] = cash + position * current_price

        # 计算回测指标
        self.results = {"portfolio_value": portfolio_value.tolist(), "trades": trades, "dates": data.index.tolist()}

        self.metrics = self.calculate_metrics(portfolio_value, trades)

        logger.info(f"回测完成: {strategy.__class__.__name__}")
        logger.info(f"总回报: {self.metrics['total_return']:.2%}, 夏普比率: {self.metrics['sharpe_ratio']:.2f}")

        return {"results": self.results, "metrics": self.metrics}

    def run_multithread_backtest(
        self,
        strategies: List[Any],
        data: pd.DataFrame,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        commission: float = 0.00015,
        slippage: float = 0.0002,
    ) -> Dict[str, Dict]:
        """
        多线程运行多个策略的回测

        Args:
            strategies: 策略列表
            data: 回测数据
            start_date: 开始日期
            end_date: 结束日期
            commission: 交易佣金率
            slippage: 滑点率

        Returns:
            各策略回测结果字典
        """
        logger.info(f"开始多线程回测，共 {len(strategies)} 个策略")

        # 筛选日期范围
        if start_date and end_date:
            data = data[(data.index >= start_date) & (data.index <= end_date)]
        elif start_date:
            data = data[data.index >= start_date]
        elif end_date:
            data = data[data.index <= end_date]

        # 为每个线程创建回测函数
        def backtest_task(strategy):
            # 线程本地初始化
            self._ensure_components_loaded()
            try:
                thread_local.risk_manager = (
                    type(self.risk_manager)(self.config) if self.risk_manager is not None else None
                )
            except Exception:
                thread_local.risk_manager = self.risk_manager

            # 运行回测
            result = self.run_backtest(strategy_or_config=strategy, data=data, commission=commission, slippage=slippage)

            return strategy.__class__.__name__, result

        # 使用线程池运行回测
        results = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {executor.submit(backtest_task, strategy): strategy for strategy in strategies}

            for future in concurrent.futures.as_completed(futures):
                strategy_name, result = future.result()
                results[strategy_name] = result

        logger.info("多线程回测完成")
        return results

    def run_rolling_backtest(
        self,
        strategy,
        data: pd.DataFrame,
        window_size: int = 252,
        step_size: int = 63,
        commission: float = 0.0003,
        slippage: float = 0.0002,
    ) -> Dict:
        """
        滚动窗口回测

        Args:
            strategy: 交易策略
            data: 回测数据
            window_size: 窗口大小（交易日）
            step_size: 步长（交易日）
            commission: 交易佣金率
            slippage: 滑点率

        Returns:
            滚动回测结果
        """
        logger.info(f"开始滚动回测: {strategy.__class__.__name__}")

        total_days = len(data)
        results = []

        # 计算窗口数量
        num_windows = (total_days - window_size) // step_size + 1

        # 准备多线程任务
        def backtest_window(window_idx):
            start_idx = window_idx * step_size
            end_idx = start_idx + window_size

            if end_idx > total_days:
                end_idx = total_days
                start_idx = end_idx - window_size

            window_data = data.iloc[start_idx:end_idx]

            # 运行回测
            result = self.run_backtest(
                strategy_or_config=strategy, data=window_data, commission=commission, slippage=slippage
            )

            return {
                "window_idx": window_idx,
                "start_date": window_data.index[0],
                "end_date": window_data.index[-1],
                "results": result,
            }

        # 使用线程池运行回测
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = [executor.submit(backtest_window, i) for i in range(num_windows)]

            for future in concurrent.futures.as_completed(futures):
                results.append(future.result())

        # 按窗口索引排序
        results.sort(key=lambda x: x["window_idx"])

        logger.info("滚动回测完成")
        return {"windows": results, "window_size": window_size, "step_size": step_size}

    def calculate_metrics(self, portfolio_value: List[float], trades: List[Dict]) -> Dict:
        """
        计算回测指标

        Args:
            portfolio_value: 组合价值序列
            trades: 交易记录

        Returns:
            指标字典
        """
        # 计算每日收益率
        returns = np.diff(portfolio_value) / portfolio_value[:-1]

        # 基本指标
        total_return = (portfolio_value[-1] - portfolio_value[0]) / portfolio_value[0]
        annualized_return = (1 + total_return) ** (252 / len(returns)) - 1 if len(returns) > 0 else 0
        volatility = np.std(returns) * np.sqrt(252) if len(returns) > 0 else 0
        sharpe_ratio = annualized_return / volatility if volatility != 0 else 0

        # 最大回撤
        cum_returns = np.cumprod(1 + returns) - 1
        running_max = np.maximum.accumulate(cum_returns)
        drawdown = cum_returns - running_max
        max_drawdown = np.min(drawdown) if len(drawdown) > 0 else 0

        # 胜率
        winning_trades = [t for t in trades if t["type"] == "sell" and t["profit"] > 0]
        win_rate = len(winning_trades) / len(trades) if len(trades) > 0 else 0

        # 风险调整后回报
        risk_adjusted_return = annualized_return / (abs(max_drawdown) + 1e-8) if max_drawdown != 0 else 0

        return {
            "total_return": total_return,
            "annualized_return": annualized_return,
            "volatility": volatility,
            "sharpe_ratio": sharpe_ratio,
            "max_drawdown": max_drawdown,
            "win_rate": win_rate,
            "risk_adjusted_return": risk_adjusted_return,
            "num_trades": len(trades),
        }

    def generate_report(self, output_dir: str = None, report_name: Optional[str] = None) -> str:
        """
        生成回测报告

        Args:
            output_dir: 报告输出目录
            report_name: 报告名称

        Returns:
            报告文件路径
        """
        if not self.results or not self.metrics:
            raise ValueError("请先运行回测")

        # 使用配置中的输出目录如果没有提供
        if output_dir is None:
            if self.config and "reporting" in self.config and "output_dir" in self.config["reporting"]:
                output_dir = self.config["reporting"]["output_dir"]
            else:
                output_dir = "backtest/results"

        # 创建输出目录/报告目录
        os.makedirs(output_dir, exist_ok=True)
        if not report_name:
            report_name = f"backtest_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        report_dir = os.path.join(output_dir, report_name)
        os.makedirs(report_dir, exist_ok=True)

        # 保存标准命名的指标、交易、权益曲线，便于系统消费与分析器加载
        metrics_df = pd.DataFrame([self.metrics])
        metrics_path = os.path.join(report_dir, "metrics.csv")
        metrics_df.to_csv(metrics_path, index=False)

        if self.results["trades"]:
            trades_df = pd.DataFrame(self.results["trades"])
            trades_path = os.path.join(report_dir, "trades.csv")
            trades_df.to_csv(trades_path, index=False)
        else:
            trades_path = None

        # 保存权益曲线
        equity_df = pd.DataFrame({"date": self.results["dates"], "equity": self.results["portfolio_value"][1:]})
        equity_curve_path = os.path.join(report_dir, "equity_curve.csv")
        equity_df.to_csv(equity_curve_path, index=False)

        # 绘制并保存标准命名的权益曲线图，供分析器引用
        plt.figure(figsize=(12, 6))
        plt.plot(self.results["dates"], self.results["portfolio_value"][1:])
        plt.title("组合价值曲线")
        plt.xlabel("日期")
        plt.ylabel("组合价值")
        plt.grid(True)
        equity_curve_png = os.path.join(report_dir, "equity_curve.png")
        plt.savefig(equity_curve_png)
        plt.close()

        # 使用结果分析器生成更详细的报告（会基于标准文件名加载）
        from backtest.results.result_analyzer import BacktestResultAnalyzer

        analyzer = BacktestResultAnalyzer(report_dir)
        report_path = analyzer.generate_report(output_dir=report_dir)

        logger.info(f"回测报告已生成: {report_path}")

        return report_path


class MultiStrategyBacktester:
    """
    多策略回测器，用于比较多个策略的表现
    """

    def __init__(self, initial_capital: float = 100000.0):
        self.initial_capital = initial_capital
        self.backtest_engine = BacktestEngine()
        self.backtest_engine.initial_capital = initial_capital
        self.strategy_results = {}

    def add_strategy(self, name: str, strategy):
        """
        添加策略

        Args:
            name: 策略名称
            strategy: 策略对象
        """
        self.strategy_results[name] = {"strategy": strategy, "results": None, "metrics": None}

    def run_all_backtests(
        self,
        data: pd.DataFrame,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        commission: float = 0.0003,
        slippage: float = 0.0002,
    ):
        """
        运行所有策略的回测

        Args:
            data: 回测数据
            start_date: 开始日期
            end_date: 结束日期
            commission: 交易佣金率
            slippage: 滑点率
        """
        for name, strategy_info in self.strategy_results.items():
            result = self.backtest_engine.run_backtest(
                strategy_or_config=strategy_info["strategy"],
                data=data,
                start_date=start_date,
                end_date=end_date,
                commission=commission,
                slippage=slippage,
            )
            self.strategy_results[name]["results"] = result["results"]
            self.strategy_results[name]["metrics"] = result["metrics"]

    def compare_strategies(self, output_dir: str = "reports", report_name: Optional[str] = None) -> str:
        """
        比较所有策略并生成比较报告

        Args:
            output_dir: 报告输出目录
            report_name: 报告名称

        Returns:
            报告文件路径
        """
        # 创建输出目录
        os.makedirs(output_dir, exist_ok=True)

        # 生成报告名称
        if not report_name:
            report_name = f"strategy_comparison_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

        # 收集所有策略的指标
        metrics_list = []
        for name, strategy_info in self.strategy_results.items():
            if strategy_info["metrics"]:
                metrics = strategy_info["metrics"].copy()
                metrics["strategy_name"] = name
                metrics_list.append(metrics)

        # 保存指标比较到CSV
        metrics_df = pd.DataFrame(metrics_list)
        metrics_path = os.path.join(output_dir, f"{report_name}_comparison.csv")
        metrics_df.to_csv(metrics_path, index=False)

        # 绘制策略比较图
        plt.figure(figsize=(12, 6))
        for name, strategy_info in self.strategy_results.items():
            if strategy_info["results"]:
                plt.plot(strategy_info["results"]["dates"], strategy_info["results"]["portfolio_value"][1:], label=name)
        plt.title("策略表现比较")
        plt.xlabel("日期")
        plt.ylabel("组合价值")
        plt.legend()
        plt.grid(True)
        comparison_plot_path = os.path.join(output_dir, f"{report_name}_comparison.png")
        plt.savefig(comparison_plot_path)
        plt.close()

        logger.info(f"策略比较报告已生成: {output_dir}")

        return output_dir
