"""回测引擎模块

提供完整的回测功能，包括事件驱动回测、滚动窗口回测等
"""

import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from zinfra.persistence.structures import MarketData, Portfolio
from zservices.backtest.reports.standard_report import StandardReport
from zservices.events import MarketEvent, OrderEvent, SignalEvent

logger = logging.getLogger(__name__)


class BacktestEngine:
    """回测引擎类，用于评估交易策略的历史表现

    功能包括：单策略回测、多线程处理、优化的数据加载和预处理
    """

    def __init__(self, config_manager=None, config=None):
        """初始化回测引擎

        Args:
            config_manager: 配置管理器
            config: 配置字典

        """
        if config_manager:
            self.config_manager = config_manager
            self.config = config_manager.get_config()
        else:
            # 使用统一的配置对象
            self.config = config or {}

        # 从配置中获取回测相关参数
        backtest_config = self.config.get("backtest", {})

        # 初始化数据管理器
        self.data_manager = None
        self._data_manager_initialized = False

        # 初始化信号转换器
        self.signal_converter = None

        # 初始化仓位管理器
        self.position_manager = None
        self._position_manager_initialized = False

        # 初始化其他组件（延迟加载，避免循环导入）
        self.ssot_evaluator = None
        self._ssot_evaluator_initialized = False

        # 线程安全相关
        self.data_cache = {}  # 数据缓存
        self.lock = threading.Lock()  # 线程锁，用于保护共享资源

        # 回测结果
        self.report = None

        # 性能优化参数
        self.max_workers = backtest_config.get("max_workers", 4)
        self.chunk_size = backtest_config.get("chunk_size", 1000)
        self.enable_cache = backtest_config.get("enable_cache", True)

        logger.info("回测引擎初始化完成")

    def _ensure_components_loaded(self):
        """确保所有组件已加载"""
        if not self._data_manager_initialized:
            try:
                from data.data_manager import DataManager

                self.data_manager = DataManager(self.config)
                self._data_manager_initialized = True
            except ImportError:
                logger.warning("无法加载DataManager，数据加载功能不可用")

        # 其他组件的延迟加载可以在这里添加
        # try:
        #     from evaluation.ssot_evaluator import SSOTEvaluator
        #     self.ssot_evaluator = SSOTEvaluator(self.config)
        #     self._ssot_evaluator_initialized = True
        # except ImportError:
        #         logger.warning("无法加载SSOTEvaluator，策略评估功能不可用")

    def load_and_preprocess_data(
        self,
        symbol: str,
        start_date=None,
        end_date=None,
        data_source=None,
        force_refresh=False,
    ) -> pd.DataFrame:
        """加载并预处理数据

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
        start_date = start_date or self.config.get("backtest", {}).get("start_date")
        end_date = end_date or self.config.get("backtest", {}).get("end_date")

        logger.info(f"加载数据: {symbol}, 日期范围: {start_date} 至 {end_date}")

        # 使用数据管理器加载数据
        try:
            data = self.data_manager.get_data(
                symbol=symbol,
                start_date=start_date,
                end_date=end_date,
                data_source=data_source,
                force_refresh=force_refresh,
            )
        except Exception as e:
            logger.error(f"加载数据失败: {e}")
            return pd.DataFrame()

        return self._preprocess_data(data)

    def _preprocess_data(self, data: pd.DataFrame) -> pd.DataFrame:
        """数据预处理

        Args:
            data: 原始数据

        Returns:
            预处理后的数据

        """
        if data.empty:
            return data

        # 确保索引是日期类型，尽量避免重复处理和KeyError
        try:
            # 优化使用显式的'date'列
            if "date" in data.columns:
                # 如果是字符串或对象类型则转为datetime
                if data["date"].dtype == "object":
                    data["date"] = pd.to_datetime(data["date"], errors="coerce")
                    # 丢弃无法解析的行
                    data = data.dropna(subset=["date"])
                    data = data.set_index("date")
            else:
                # 备选：尝试寻找可能的日期列
                cand_cols = [
                    c
                    for c in data.columns
                    if any(k in c.lower() for k in ["date", "日期", "time", "datetime"])
                ]
                if cand_cols:
                    data = data.set_index(cand_cols[0])
                # 备备选：尝试将现有索引解析成日期
                elif not isinstance(data.index, pd.DatetimeIndex):
                    try:
                        new_index = pd.to_datetime(data.index, errors="coerce")
                        # 检查是否大量解析失败
                        missing_count = int(new_index.isna().to_numpy().sum())
                        if missing_count < len(data) * 0.5:
                            data.index = new_index
                        else:
                            logger.warning(
                                "数据缺少可识别的日期列且索引无法完全解析为日期，保持原样以避免数据损失",
                            )
                    except Exception:
                        logger.warning("数据索引日期解析失败，保持原样")
        except Exception as e:
            logger.error(f"预处理阶段设置日期索引失败: {e}")

        # 排序数据（若索引可排序）
        try:
            data = data.sort_index()
        except Exception as e:
            logger.warning(f"排序数据失败: {e}")

        # 填充缺失值
        try:
            data = data.ffill().bfill()
        except Exception as e:
            logger.warning(f"填充缺失值失败: {e}")

        # 计算常用技术指标（在必要时存在时进行）
        try:
            if "close" in data.columns:
                # 计算收益率
                data["returns"] = data["close"].pct_change()
                # 波动率需要returns滚动窗口
                data["volatility"] = data["returns"].rolling(window=20).std()
        except Exception as e:
            logger.warning(f"计算技术指标失败: {e}")

        return data

    def run_event_driven_backtest(
        self,
        strategy_manager,
        market_data: MarketData,
        initial_cash: float = 100000,
        commission: float = 0.001,
        slippage: float = 0.001,
        start_date=None,
        end_date=None,
    ) -> dict[str, Any]:
        """运行事件驱动回测，支持多策略

        Args:
            strategy_manager: 策略管理器
            market_data: 回测数据
            initial_cash: 初始资金
            commission: 交易佣金率
            slippage: 滑点率
            start_date: 回测开始日期

        Returns:
            一个字典，包含每个策略标签及其对应的最终资产组合

        """
        logger.info(f"开始事件驱动回测，初始资金: {initial_cash}，支持多策略")

        # 事件队列
        events = []

        # 为每个策略创建一个独立的资产组合
        portfolios = {}
        for strategy_tag in strategy_manager.get_strategy_tags():
            portfolios[strategy_tag] = Portfolio(initial_cash, commission, slippage)

        # 初始时，为每个代码生成一个MarketEvent
        symbols = market_data.get_symbols()
        dates = market_data.get_dates()

        for date in dates:
            for symbol in symbols:
                events.append(MarketEvent(symbol, date))

        # 处理事件队列
        for event in events:
            if isinstance(event, MarketEvent):
                # 策略基于新的市场数据，为所有策略生成交易信号
                signals = strategy_manager.generate_signals(event)

                # 将信号添加到事件队列
                events.extend(signals)

                # 触发所有资产组合处理下一个交易日的数据，并记录每日状态
                for portfolio in portfolios.values():
                    # 更新当前市场价格
                    portfolio.update_market_value(market_data.get_snapshot(event.data_date))
                    # 记录每日状态
                    portfolio.record_daily_state(event.data_date)

            elif isinstance(event, SignalEvent):
                # 根据信号的策略标签，由对应的资产组合处理
                if event.strategy_tag not in portfolios:
                    logger.warning(f"收到未知策略标签的信号: {event.strategy_tag}")
                    continue

                # 订单事件应包含策略标签，以便正确的资产组合处理
                if event.strategy_tag in portfolios:
                    order = portfolios[event.strategy_tag].generate_order(event)
                    if order:
                        events.append(order)
                else:
                    logger.warning(f"收到未知策略标签的订单: {event.strategy_tag}")

            elif isinstance(event, OrderEvent):
                # 填充事件也应包含策略标签
                if event.strategy_tag not in portfolios:
                    logger.warning(f"收到未知策略标签的填充事件: {event.strategy_tag}")
                    continue

                # 回测结束，更新所有资产组合的最终价值
        for tag, portfolio in portfolios.items():
            logger.info(f"策略 '{tag}' 回测完成。最终组合价值: {portfolio.total_value:.2f}")

        # 生成报告对象 (可能需要调整以支持多组合)
        # 此处仅为示例，选择第一个组合的报告
        if portfolios:
            first_portfolio = list(portfolios.values())[0]
            if hasattr(first_portfolio, "portfolio_history") and first_portfolio.portfolio_history:
                self.report = StandardReport(
                    first_portfolio.portfolio_history,
                    first_portfolio.trades,
                )
            else:
                # 如果历史记录为空或格式不正确，则创建一个空的报告
                self.report = StandardReport(pd.DataFrame(columns=["equity"]), [])

        return portfolios

    def run_single_strategy_backtest(
        self,
        strategy,
        market_data: MarketData,
        initial_cash: float = 100000,
        commission: float = 0.001,
        slippage: float = 0.001,
        start_date=None,
        end_date=None,
    ) -> dict[str, Any]:
        """为单个、动态生成的策略运行事件驱动回测。

        Args:
            strategy (BaseStrategy): 单个策略的实例。
            market_data (MarketData): 包含所有标的历史市场数据的对象。
            initial_cash (float): 初始资金。
            commission (float): 交易佣金。
            slippage (float): 交易滑点。
            start_date (pd.Timestamp, optional): 回测开始日期. Defaults to None.
            end_date (pd.Timestamp, optional): 回测结束日期. Defaults to None.

        Returns:
            一个字典，包含该策略账户的资产组合和历史和交易历史。

        """
        # 根据 start_date 和 end_date 筛选 market_data
        if start_date or end_date:
            market_data = market_data.filter_by_date_range(start_date, end_date)

        if market_data.is_empty():
            logger.error("筛选后的市场数据为空，无法进行回测")
            return {}

        logger.info(f"开始为单个动态策略 '{strategy.name}' 运行事件驱动回测")

        # 1. 为这个单一策略创建一个临时的 StrategyManager
        from backtest.strategy_manager import StrategyManager

        temp_strategy_manager = StrategyManager()
        temp_strategy_manager.add_strategy(strategy)

        # 2. 调用标准事件驱动回测方法
        portfolios = self.run_event_driven_backtest(
            strategy_manager=temp_strategy_manager,
            market_data=market_data,
            initial_cash=initial_cash,
            commission=commission,
            slippage=slippage,
            start_date=start_date,
            end_date=end_date,
        )

        # 返回该策略的结果
        if strategy.name in portfolios:
            return {
                "portfolio": portfolios[strategy.name],
                "portfolio_history": portfolios[strategy.name].portfolio_history,
                "trades": portfolios[strategy.name].trades,
            }
        logger.error(f"策略 '{strategy.name}' 的回测结果未找到")
        return {}

    def run_rolling_window_backtest(
        self,
        strategy_manager,
        market_data: MarketData,
        initial_cash: float = 100000,
        commission: float = 0.001,
        slippage: float = 0.001,
        window_size: int = 252,
        step_size: int = 21,
    ) -> dict[str, list[dict[str, Any]]]:
        """滚动窗口回测，支持通过 StrategyManager 运行多策略回测

        Args:
            strategy_manager: 策略管理器实例
            market_data: 回测数据
            initial_cash: 初始资金
            commission: 交易佣金率
            slippage: 滑点率
            window_size: 窗口大小（交易日）
            step_size: 步长（交易日）

        Returns:
            滚动回测结果，包含每个策略在每个窗口的表现

        """
        logger.info("开始多策略滚动回测")

        if market_data.is_empty():
            logger.error("市场数据为空。")
            return {}

        dates = market_data.get_dates()
        results: dict[str, list[dict[str, Any]]] = {
            tag: [] for tag in strategy_manager.get_strategy_tags()
        }

        # 滚动窗口回测
        for i in range(0, len(dates) - window_size + 1, step_size):
            window_start = dates[i]
            window_end = dates[i + window_size - 1]

            logger.info(f"滚动窗口: {window_start} 到 {window_end}")

            # 筛选窗口数据
            window_data = market_data.filter_by_date_range(window_start, window_end)

            # 运行回测
            portfolios = self.run_event_driven_backtest(
                strategy_manager=strategy_manager,
                market_data=window_data,
                initial_cash=initial_cash,
                commission=commission,
                slippage=slippage,
            )

            # 收集结果
            for tag, portfolio in portfolios.items():
                # 现在result返回的是Portfolio对象，需要获取portfolio_history
                if (
                    hasattr(portfolio, "portfolio_history")
                    and not portfolio.portfolio_history.empty
                ):
                    final_value = portfolio.portfolio_history["total_value"].iloc[-1]
                else:
                    # 简单地将最终组合价值作为性能指标
                    final_value = portfolio.total_value

                results[tag].append(
                    {
                        "window_start": window_start,
                        "window_end": window_end,
                        "final_value": final_value,
                        "return": (final_value - initial_cash) / initial_cash,
                    },
                )

        # 将窗口索引排序
        for tag in results:
            results[tag] = sorted(results[tag], key=lambda x: x["window_start"])

        logger.info("滚动回测完成")
        return results

    def generate_report(self, output_dir: str | None = None, report_name: str | None = None) -> str:
        """生成回测报告

        Args:
            output_dir: 报告输出目录
            report_name: 报告名称

        Returns:
            报告文件路径

        """
        if not self.report:
            raise ValueError("请先运行回测并生成报告对象")

        # 使用配置中的输出目录如果没有提供
        if not output_dir:
            output_dir = self.config.get("backtest", {}).get("output_dir", "reports")

        # 创建输出目录/报告目录
        output_path = Path(output_dir)
        if report_name:
            report_dir = output_path / report_name
        else:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            report_dir = output_path / f"backtest_report_{timestamp}"

        report_dir.mkdir(parents=True, exist_ok=True)

        # --- 使用 self.report 对象的报告生成 ---

        # 1. 保存完整的标准化报告为JSON，用于归档和精确分析
        json_path = report_dir / "full_report.json"
        self.report.save_to_json(str(json_path))

        # 2. 保存下兼容性版本兼容的CSV和PNG文件，以支持 BacktestResultAnalyzer
        # 保存指标
        metrics_path = report_dir / "metrics.csv"
        self.report.save_metrics_to_csv(str(metrics_path))

        # 保存交易记录
        if self.report.trades:
            trades_path = report_dir / "trades.csv"
            self.report.save_trades_to_csv(str(trades_path))

        # 保存权益曲线数据
        equity_path = report_dir / "equity_curve.csv"
        self.report.save_equity_curve_to_csv(str(equity_path))

        # 绘制并保存权益曲线图
        try:
            chart_path = report_dir / "equity_curve.png"
            self.report.plot_equity_curve(str(chart_path))
        except Exception as e:
            logger.warning(f"生成权益曲线图失败: {e}")

        logger.info(f"回测报告已生成: {report_dir}")

        # 3. (可选) 调用结果分析器的更详细的可视化报告
        try:
            from backtest.results.result_analyzer import BacktestResultAnalyzer

            analyzer = BacktestResultAnalyzer()
            analyzer.generate_comprehensive_report(
                str(metrics_path),
                str(trades_path) if self.report.trades else None,
                str(equity_path),
                str(report_dir),
            )
        except ImportError:
            logger.warning("无法导入 BacktestResultAnalyzer，跳过详细报告生成。")
        except Exception as e:
            logger.error(f"生成详细分析报告时出错: {e}")

        return str(report_dir)
