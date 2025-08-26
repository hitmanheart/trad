import concurrent.futures
import logging
logger = logging.getLogger(__name__)
import os
import threading

from datetime import datetime
from typing import Any, Dict, List, Optional

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from backtest.configs.config_loader import BacktestConfigLoader
from backtest.data.data_manager import BacktestDataManager
from backtest.results.standard_report import StandardReport
from backtest.utils.logger import Logger
from core.signal_to_order import SignalConverter
from core.execution.paper_trading import PaperTradingPortfolio as Portfolio
from core.data.structures import MarketData, Signal
from core.execution.i_order import OrderType
from strategies.base_trader import TraderStatus
from utils.settings import settings  # 导入统一的配置对象

logger = Logger("backtest_engine")

# 线程本地存储，用于多线程回测
thread_local = threading.local()


class BacktestEngine:
    """
    回测引擎类，用于评估交易策略的历史表现
    功能包括：向量化回测、多线程处理、优化的数据加载和预处理
    """

    def __init__(self, config_manager=None, data_manager=None):
        self.config_manager = config_manager
        if config_manager:
            self.config = config_manager.get_config()
        else:
            # 使用统一的配置对象
            self.config = settings.model_dump(exclude_none=True)

        backtest_config = self.config.get("backtest", {})
        self.initial_capital = backtest_config.get("initial_capital", 100000.0)
        self.max_workers = backtest_config.get("max_workers", 4)
        self.commission_rate = backtest_config.get("commission_rate", 0.00015)
        self.slippage_rate = backtest_config.get("slippage_rate", 0.0002)
        self.cache_data = backtest_config.get("cache_data", True)

        # 初始化数据管理器
        if data_manager is None:
            self.data_manager = BacktestDataManager(data_cache_dir="backtest/data/cache")
        else:
            self.data_manager = data_manager
        
        # 初始化信号转换器
        signal_converter_config = backtest_config.get("signal_converter", {})
        self.signal_converter = SignalConverter(
            price_field=signal_converter_config.get("price_field", "close"),
            min_trade_value=signal_converter_config.get("min_trade_value", 200.0)
        )

        # 初始化其他组件（延迟加载，避免循环导入）
        self.risk_manager = None
        self.strategy_evaluator = None
        self.results = {}
        self.metrics = {}
        self.report = None
        self.data_cache = {}  # 数据缓存
        self.lock = threading.Lock()  # 线程锁，用于保护共享资源
        self.strategy = None
        if self.config.get("strategy", {}).get("name"):
            self.strategy = self._create_strategy_from_config(self.config)

    def _ensure_components_loaded(self):
        """确保所有组件已加载"""
        if self.risk_manager is None:
            try:
                from strategies.risk.risk_manager import RiskManager

                self.risk_manager = RiskManager()
            except ImportError:
                self.risk_manager = None
                logger.warning("无法加载RiskManager，风险管理功能不可用")

        if self.strategy_evaluator is None:
            try:
                from core.evaluation.ssot_evaluator import SSOTEvaluator
                self.strategy_evaluator = SSOTEvaluator()
            except ImportError:
                logger.warning("无法加载SSOTEvaluator，策略评估功能不可用")

    def _create_strategy_from_config(self, config: Dict):
        """根据配置创建策略实例"""
        from strategies.simple_trader import SimpleTrader
        from strategies.mock_strategy import MockStrategy
        # Future strategies can be added here
        STRATEGY_MAPPING = {
            'SimpleTrader': SimpleTrader,
            'MockStrategy': MockStrategy,
        }
        
        try:
            strategy_config = config.get("strategy", {})
            strategy_name = strategy_config.get("name")

            if not strategy_name:
                raise ValueError("Config must contain a 'strategy.name'")

            strategy_class = STRATEGY_MAPPING.get(strategy_name)

            if not strategy_class:
                raise ValueError(f"Unknown strategy: {strategy_name}")

            # The strategy config is passed, which contains the 'params'
            return strategy_class(config=strategy_config)

        except Exception as e:
            logger.error(f"Failed to create strategy from config: {e}", exc_info=True)
            raise

    def load_data(
        self,
        symbol: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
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
                        c for c in data.columns if any(k in c.lower() for k in ["date", "日期", "time", "datetime"])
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
                                logger.warn("数据缺少可识别的日期列且索引无法完全解析为日期，保持原样以避免数据损坏")
                        except Exception:
                            logger.warn("数据索引日期解析失败，保持原样")
        except Exception as e:
            logger.error(f"预处理阶段设置日期索引失败: {e}")

        # 排序数据（若索引可排序）
        try:
            data.sort_index(inplace=True)
        except Exception as e:
            logger.warning(f"排序数据失败: {e}")

        # 填充缺失值
        try:
            data.ffill(inplace=True)
            data.bfill(inplace=True)
        except Exception as e:
            logger.warning(f"填充缺失值失败: {e}")

        # 计算常用技术指标（在必要列存在时进行）
        try:
            if all(col in data.columns for col in ["close"]):
                data["returns"] = data["close"].pct_change()
                # 波动率需要returns滚动窗口
                data["volatility"] = data["returns"].rolling(window=20).std() * np.sqrt(252)
        except Exception as e:
            logger.warn(f"计算技术指标失败: {e}")

        return data

    def run_backtest_event_driven(self, market_data: MarketData) -> pd.DataFrame:
        """
        执行事件驱动回测。

        Args:
            market_data (MarketData): 包含所有标的历史市场数据的对象。

        Returns:
            pd.DataFrame: 包含每日投资组合价值和性能指标的回测结果。
        """
        from core.execution.paper_trading import PaperTradingPortfolio, PaperTradingVenue

        # 1. 初始化
        # 重置关键组件以确保回测环境的纯净
        self.portfolio = PaperTradingPortfolio(initial_cash=self.initial_capital)
        backtest_config = self.config.get("backtest", {})
        signal_converter_config = backtest_config.get("signal_converter", {})
        self.signal_converter = SignalConverter(
            price_field=signal_converter_config.get("price_field", "close"),
            min_trade_value=signal_converter_config.get("min_trade_value", 200.0)
        )
        self.execution_handler = PaperTradingVenue(
            venue_id="paper_trading_venue",
            config=backtest_config.get("execution", {}),
            portfolio=self.portfolio,
            _match_on_send=False
        )
        self.portfolio.execution_handler = self.execution_handler

        # 使用 self 的组件
        portfolio = self.portfolio
        signal_converter = self.signal_converter
        execution_handler = self.execution_handler
        strategy = self.strategy
        
        if not strategy.get_status() in [TraderStatus.INITIALIZED, TraderStatus.RUNNING]:
            logger.warning(f"策略 {strategy.name} 未初始化，现在进行初始化。")
            strategy.initialize()

        logger.info(f"开始事件驱动回测... 初始资金: {portfolio.initial_capital}")
        
        # 2. 回测循环
        all_dates = list(market_data.iter_dates())
        if not all_dates:
            logger.warning("市场数据为空，无法进行回测。")
            return portfolio.get_daily_portfolio_history()

        previous_market_snapshot = None
        for timestamp, market_snapshot in all_dates:
            logger.info(f"--- New Day: {timestamp.date()} ---")
            
            # 1. 使用当前的市场快照更新组合价值，作为今天决策的基准
            portfolio.update_market_value(market_snapshot)

            # 提取所有资产的收盘价，并设置为前一交易日收盘价
            # 这是为了满足交易所的涨跌停板和市价单估价要求
            close_prices = {
                asset: data['close']
                for asset, data in market_snapshot.items()
                if 'close' in data and pd.notna(data['close'])
            }
            self.execution_handler.set_previous_close_prices(close_prices)
            
            logger.info(f"[Decision Base] Portfolio Value for {timestamp.date()}: {portfolio.total_value:.2f}, Cash: {portfolio.cash:.2f}")

            # 2. 为每个资产生成交易信号
            signal_objects: List[Signal] = []
            logger.info(f"Processing market snapshot for {timestamp.date()}: {market_snapshot}")
            
            for symbol, asset_data in market_snapshot.items():
                logger.info(f"Making decision for {symbol} with data: {asset_data}")
                decision = strategy.make_decision(asset_data, self.portfolio)
                logger.info(f"Got decision for {symbol}: {decision}")
                
                if decision and decision.get("action") != "hold" and "target_position" in decision:
                    signal_obj = Signal(
                        symbol=symbol,
                        target_position=decision["target_position"],
                        signal_source=strategy.name,
                        timestamp=timestamp
                    )
                    signal_objects.append(signal_obj)
            
            if signal_objects:
                logger.info(f"Generated signals: {[s.__dict__ for s in signal_objects]}")

                # 2. 如果有信号，则统一转换为订单
                orders = self.signal_converter.convert(
                    portfolio=self.portfolio,
                    signals=signal_objects,
                    latest_market_data=market_snapshot,
                )

                # 调试日志：检查生成的订单
                if orders:
                    logger.info(f"[DEBUG] Generated {len(orders)} orders for timestamp {timestamp}.")
                    for i, order in enumerate(orders):
                        logger.info(f"[DEBUG]   Order #{i+1}: {str(order)}")

                    logger.info(f"Converted to orders: {[str(o) for o in orders]}")
                    logger.info(f"--> Sending {len(orders)} orders to execution handler...")
                    # 3. 发送所有生成的订单
                    for order in orders:
                        self.execution_handler.send_order(order=order)
                    logger.info(f"--> Finished sending orders.")
                else:
                    logger.info(f"[DEBUG] No orders generated for timestamp {timestamp}.")

            # 处理订单执行
            logger.info(f"--> Processing orders for timestamp {timestamp.date()}...")
            trades = execution_handler.process_orders(timestamp, market_snapshot)
            logger.info(f"--> Finished processing orders.")

            # The portfolio is updated within process_orders. Here, we just log the trades.
            if trades:
                logger.info(f"Received {len(trades)} trades from execution handler.")
                for trade in trades:
                    logger.info(f"  Trade processed: {trade}")
                logger.info("Finished logging trades for this timestamp.")

            # 在处理完所有事务后再次更新和记录最终状态
            portfolio.update_market_value(market_snapshot)
            logger.info(f"[After] Portfolio Value: {portfolio.total_value:.2f}, Cash: {portfolio.cash:.2f}")
            
            # 记录每日投资组合快照
            portfolio.record_daily_snapshot(timestamp.date())
            positions_summary = {p: q for p, q in portfolio.get_all_positions().items()}
            logger.info(f"[After] Positions: {positions_summary}")

            # 为下一次循环准备数据
            previous_market_snapshot = market_snapshot





        # 3. 完成与返回
        logger.info("回测完成。正在生成性能报告...")
        portfolio.create_performance_report()
        return portfolio.get_daily_portfolio_history()



    def run_rolling_backtest(
        self,
        strategy,
        market_data: MarketData,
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

        if len(market_data.data) != 1:
            raise ValueError("滚动回测目前只支持单一资产的 MarketData")
        
        symbol = list(market_data.data.keys())[0]
        data = market_data.get_data_for_symbol(symbol)

        if data is None or data.empty:
            logger.error("滚动回测的数据为空。")
            return {}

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

            # 为窗口创建一个新的 MarketData 对象
            window_market_data = MarketData(data={symbol: window_data})

            # 运行回测
            result = self.run_backtest_event_driven(
                market_data=window_market_data, strategy=strategy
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



    def generate_report(self, output_dir: Optional[str] = None, report_name: Optional[str] = None) -> str:
        """
        生成回测报告

        Args:
            output_dir: 报告输出目录
            report_name: 报告名称

        Returns:
            报告文件路径
        """
        if not self.report:
            raise ValueError("请先运行回测并生成报告对象")

        # 使用配置中的输出目录如果没有提供
        if output_dir is None:
            reporting_config = settings.backtest.get("reporting", {})
            output_dir = reporting_config.get("output_dir", "backtest/results")

        # 创建输出目录/报告目录
        os.makedirs(output_dir, exist_ok=True)
        if not report_name:
            report_name = f"backtest_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        report_dir = os.path.join(output_dir, report_name)
        os.makedirs(report_dir, exist_ok=True)

        # --- 使用 self.report 对象生成报告 ---

        # 1. 保存完整的标准化报告为 JSON，用于归档和精确分析
        full_report_path = os.path.join(report_dir, "standard_report.json")
        self.report.to_json(full_report_path)

        # 2. 保存与旧版本兼容的 CSV 和 PNG 文件，以支持 BacktestResultAnalyzer
        
        # 保存指标
        metrics_df = pd.DataFrame([self.report.metrics])
        metrics_path = os.path.join(report_dir, "metrics.csv")
        metrics_df.to_csv(metrics_path, index=False)

        # 保存交易记录
        if self.report.trades:
            trades_df = pd.DataFrame(self.report.trades)
            trades_path = os.path.join(report_dir, "trades.csv")
            trades_df.to_csv(trades_path, index=False)

        # 保存权益曲线数据
        equity_df = self.report.portfolio_df.reset_index()
        equity_curve_path = os.path.join(report_dir, "equity_curve.csv")
        equity_df.to_csv(equity_curve_path, index=False)

        # 绘制并保存权益曲线图
        plt.figure(figsize=(12, 6))
        plt.plot(self.report.portfolio_df.index, self.report.portfolio_df['equity'])
        plt.title("组合价值曲线")
        plt.xlabel("日期")
        plt.ylabel("组合价值")
        plt.grid(True)
        equity_curve_png = os.path.join(report_dir, "equity_curve.png")
        plt.savefig(equity_curve_png)
        plt.close()

        # 3. (可选) 调用结果分析器生成更详细的可视化报告
        try:
            from backtest.results.result_analyzer import BacktestResultAnalyzer
            analyzer = BacktestResultAnalyzer(report_dir)
            report_path = analyzer.generate_report(output_dir=report_dir)
            logger.info(f"详细分析报告已生成: {report_path}")
        except ImportError:
            logger.warning("无法导入 BacktestResultAnalyzer，跳过详细报告生成。")
        except Exception as e:
            logger.error(f"生成详细分析报告时出错: {e}")

        return report_dir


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
