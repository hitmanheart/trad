import logging
import os
import queue
import threading

from datetime import datetime
from typing import Dict, Optional

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from backtest.data_handling.data_manager import BacktestDataManager
from core.data.structures import MarketData, Portfolio
from core.logging.log_config import get_logger
from core.position_sizing.sizer_engines import AbstractPositionSizer, FixedPositionSizer
from core.settings import settings
from core.signal_to_order import SignalConverter
from core.strategies.base_strategy import BaseStrategy
from strategies.risk.risk_manager import RiskManager


class BacktestEngine:
"""
回测引擎类，用于评估交易策略的历史表现
功能包括：向量化回测、多线程处理、优化的数据加载和预处理
"""

        self.config_manager = config_manager
        if config_manager:
            self.config = config_manager.get_config()
        else:
            # 使用统一的配置对象
            self.config = settings.model_dump(exclude_none=True)

            self.max_workers = backtest_config.get("max_workers", 4)
            self.commission_rate = backtest_config.get("commission_rate", 0.00015)
            self.slippage_rate = backtest_config.get("slippage_rate", 0.0002)
            self.cache_data = backtest_config.get("cache_data", True)

            # 初始化数据管理器
            if data_manager is None:

                self.data_manager = BacktestDataManager(data_loader=data_loader, data_cache_dir="trad_data/cache")
            else:
                self.data_manager = data_manager

                # 初始化信号转换器
                self.signal_converter = SignalConverter(
)

                # 初始化仓位定尺器
                if position_sizer is None:
                    self.position_sizer = FixedPositionSizer()
                else:
                    self.position_sizer = position_sizer

                    # 初始化其他组件（延迟加载，避免循环导入）
                    self.risk_manager = None
                    self.strategy_evaluator = None
                    self.results = {}
                    self.metrics = {}
                    self.report: Optional[StandardReport] = None
                    self.data_cache = {}  # 数据缓存
                    self.lock = threading.Lock()  # 线程锁，用于保护共享资源
                    self.transactions = []
                    # self.strategy = None
                    # if self.config.get("strategy", {}).get("name"):
                        #     self.strategy = self._create_strategy_from_config(self.config)

                        def __getstate__(self):
del state["lock"]
return state

                                def __setstate__(self, state):
self.__dict__.update(state)
                                    # 在反序列化后重新创建锁
                                    self.lock = threading.Lock()

                                    def _ensure_components_loaded(self):
"""确保所有组件已加载"""
                                        if self.risk_manager is None:
                                            try:
                                                self.risk_manager = RiskManager()
                                                except ImportError:
                                                    self.risk_manager = None

                                                    # if self.strategy_evaluator is None:
                                                            #         from core.evaluation.ssot_evaluator import SSOTEvaluator
                                                            #         self.strategy_evaluator = SSOTEvaluator()
                                                            #     except ImportError:
                                                                #         logger.warning("无法加载SSOTEvaluator，策略评估功能不可用")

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
logger.info(f"加载数据: {symbol}, 日期范围: {start_date} 至 {end_date}")

                                                                                        # 使用数据管理器加载数据
                                                                                        try:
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
                                                                                                                            else:
                                                                                                                                # 回退：尝试寻找可能的日期列
c for c in data.columns if any(k in c.lower() for k in ["date", "日期", "time", "datetime"])

                                                                                                                                            data[cand] = pd.to_datetime(data[cand], errors="coerce")
                                                                                                                                        else:
                                                                                                                                            # 再回退：尝试把现有索引解析成日期
                                                                                                                                            try:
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

                                                                                                                                                                                        def run_backtest_event_driven(
self,
strategy_manager: StrategyManager,
) -> Dict[str, Portfolio]:
"""
运行事件驱动回测，支持多策略

Args:
strategy_manager: 策略管理器
market_data: 回测数据
initial_cash: 初始资金
commission: 交易佣金率
slippage: 滑点率

Returns:
一个字典，包含每个策略标签及其对应的最终投资组合
"""
logger.info(f"开始事件驱动回测，初始资金: {initial_cash}，支持多策略")

                                                                                                                                                                                                        portfolios: Dict[str, Portfolio] = {}

                                                                                                                                                                                                        # 为每个策略创建一个独立的投资组合
                                                                                                                                                                                                            portfolios[tag] = Portfolio(

                                                                                                                                                                                                            # 初始时，为每个代码生成一个 MarketEvent
                                                                                                                                                                                                                for symbol in market_data.assets:
events.put(MarketEvent(symbol, start_date))

                                                                                                                                                                                                                    while True:
                                                                                                                                                                                                                        try:
                                                                                                                                                                                                                            except queue.Empty:
break

                                                                                                                                                                                                                                    # 策略基于新的市场数据，为所有策略生成交易信号
events.put(signal)

                                                                                                                                                                                                                                        # 触发所有投资组合处理下一个交易日的数据，并记录每日状态
                                                                                                                                                                                                                                        for portfolio in portfolios.values():
                                                                                                                                                                                                                                            # 更新当前市场价值
portfolio.update_market_value(market_data.get_snapshot(event.data_date))
                                                                                                                                                                                                                                            # 记录每日状态
portfolio.record_daily_state(event.data_date)

                                                                                                                                                                                                                                        elif event.type == EventType.SIGNAL:
                                                                                                                                                                                                                                            # 根据信号的策略标签，由对应的投资组合处理
                                                                                                                                                                                                                                            if event.strategy_tag in portfolios:
portfolios[event.strategy_tag].process_signal(event)
                                                                                                                                                                                                                                            else:
logger.warning(f"收到未知策略标签的信号: {event.strategy_tag}")

                                                                                                                                                                                                                                            elif event.type == EventType.ORDER:
                                                                                                                                                                                                                                                # 订单事件应包含策略标签，以便正确的投资组合处理
                                                                                                                                                                                                                                                if event.strategy_tag in portfolios:
events.put(fill_event)
                                                                                                                                                                                                                                                    else:
logger.warning(f"收到未知策略标签的订单: {event.strategy_tag}")

                                                                                                                                                                                                                                                    elif event.type == EventType.FILL:
                                                                                                                                                                                                                                                        # 填充事件也应包含策略标签
                                                                                                                                                                                                                                                        if event.strategy_tag in portfolios:
portfolios[event.strategy_tag].process_fill(event)
                                                                                                                                                                                                                                                        else:
logger.warning(f"收到未知策略标签的填充事件: {event.strategy_tag}")

                                                                                                                                                                                                                                                            # 回测结束，更新所有投资组合的最终价值
                                                                                                                                                                                                                                                            for tag, portfolio in portfolios.items():
                                                                                                                                                                                                                                                                # portfolio.update_portfolio_value()  # Redundant, value is updated on each market event
logger.info(f"策略 '{tag}' 回测完成。最终组合价值: {portfolio.total_value:.2f}")

                                                                                                                                                                                                                                                                # 生成报告对象 (可能需要调整以支持多组合)
                                                                                                                                                                                                                                                                # 此处仅为示例，选择第一个组合生成报告
                                                                                                                                                                                                                                                                if portfolios:
                                                                                                                                                                                                                                                                    # 将 history 列表转换为 DataFrame
                                                                                                                                                                                                                                                                        history_df.rename(columns={"total_value": "equity"}, inplace=True)
                                                                                                                                                                                                                                                                        self.report = StandardReport(history_df, self.transactions)
                                                                                                                                                                                                                                                                    else:
                                                                                                                                                                                                                                                                        # 如果历史记录为空或格式不正确，则创建一个空的报告
                                                                                                                                                                                                                                                                        self.report = StandardReport(pd.DataFrame(columns=["equity"]), [])

return portfolios

                                                                                                                                                                                                                                                                        def run_single_strategy_backtest(
self,
strategy: BaseStrategy,
market_data: MarketData,
                                                                                                                                                                                                                                                                            start_date: pd.Timestamp = None,
                                                                                                                                                                                                                                                                            end_date: pd.Timestamp = None,
) -> Dict[str, pd.DataFrame]:
"""
专为单个、动态生成的策略运行事件驱动回测。

Args:
strategy (BaseStrategy): 单个策略的实例。
market_data (MarketData): 包含所有标的历史市场数据的对象。
start_date (pd.Timestamp, optional): 回测开始日期. Defaults to None.
end_date (pd.Timestamp, optional): 回测结束日期. Defaults to None.

Returns:
一个字典，包含该策略账户的投资组合历史和交易历史。
"""
                                                                                                                                                                                                                                                                                        # 根据 start_date 和 end_date 筛选 market_data
                                                                                                                                                                                                                                                                                        if start_date:
                                                                                                                                                                                                                                                                                            market_data.data = {symbol: df[df.index >= start_date] for symbol, df in market_data.data.items()}
                                                                                                                                                                                                                                                                                            if end_date:
                                                                                                                                                                                                                                                                                                market_data.data = {symbol: df[df.index <= end_date] for symbol, df in market_data.data.items()}

logger.info(f"开始为单个动态策略 '{strategy.name}' 进行事件驱动回测")

                                                                                                                                                                                                                                                                                                # 1. 为这个单一策略创建一个临时的 StrategyManager

                                                                                                                                                                                                                                                                                                # 2. 调用标准事件驱动回测方法

                                                                                                                                                                                                                                                                                                # 提取该策略的结果

return {"portfolio_history": portfolio.get_daily_portfolio_history(), "trade_history": portfolio.trade_history}

                                                                                                                                                                                                                                                                                                    def run_rolling_backtest(
self,
strategy_manager,
market_data: MarketData,
                                                                                                                                                                                                                                                                                                        window_size: int = 252,
                                                                                                                                                                                                                                                                                                        step_size: int = 63,
                                                                                                                                                                                                                                                                                                        commission: float = 0.0003,
                                                                                                                                                                                                                                                                                                        slippage: float = 0.0002,
) -> Dict:
"""
滚动窗口回测，支持通过 StrategyManager 进行多策略回测

Args:
strategy_manager: 策略管理器实例
market_data: 回测数据
window_size: 窗口大小（交易日）
step_size: 步长（交易日）
commission: 交易佣金率
slippage: 滑点率

Returns:
滚动回测结果，包含每个策略在每个窗口的表现
"""
logger.info("开始多策略滚动回测")

                                                                                                                                                                                                                                                                                                                    # 获取所有日期
logger.error("市场数据为空。")
return {}

                                                                                                                                                                                                                                                                                                                            if end_idx > total_days:
                                                                                                                                                                                                                                                                                                                                    # 现在result返回的是Portfolio对象，需要获取portfolio_history
                                                                                                                                                                                                                                                                                                                                    if not portfolio_history.empty:
                                                                                                                                                                                                                                                                                                                                        # 简单地将最终组合价值作为性能指标
"end_date": window_dates[-1][0],
}

return {
"window_idx": window_idx,
"results": window_results,
}

                                                                                                                                                                                                                                                                                                                                        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_workers) as executor:

                                                                                                                                                                                                                                                                                                                                            for future in concurrent.futures.as_completed(futures):
                                                                                                                                                                                                                                                                                                                                                    if tag in results:
results[tag].append({"window_idx": res["window_idx"], **window_res})

                                                                                                                                                                                                                                                                                                                                                        # 按窗口索引排序
                                                                                                                                                                                                                                                                                                                                                        for tag in results:
                                                                                                                                                                                                                                                                                                                                                            results[tag].sort(key=lambda x: x["window_idx"])

logger.info("滚动回测完成")
return {"windows": results, "window_size": window_size, "step_size": step_size}

"""
生成回测报告

Args:
output_dir: 报告输出目录

Returns:
报告文件路径
"""
                                                                                                                                                                                                                                                                                                                                                                        if not self.report:
raise ValueError("请先运行回测并生成报告对象")

                                                                                                                                                                                                                                                                                                                                                                            # 使用配置中的输出目录如果没有提供
                                                                                                                                                                                                                                                                                                                                                                            if output_dir is None:

                                                                                                                                                                                                                                                                                                                                                                                # 创建输出目录/报告目录
                                                                                                                                                                                                                                                                                                                                                                                os.makedirs(output_dir, exist_ok=True)
                                                                                                                                                                                                                                                                                                                                                                                if not report_name:

                                                                                                                                                                                                                                                                                                                                                                                    # --- 使用 self.report 对象生成报告 ---

                                                                                                                                                                                                                                                                                                                                                                                    # 1. 保存完整的标准化报告为 JSON，用于归档和精确分析

                                                                                                                                                                                                                                                                                                                                                                                    # 2. 保存与旧版本兼容的 CSV 和 PNG 文件，以支持 BacktestResultAnalyzer

                                                                                                                                                                                                                                                                                                                                                                                    # 保存指标

                                                                                                                                                                                                                                                                                                                                                                                    # 保存交易记录
                                                                                                                                                                                                                                                                                                                                                                                    if self.report.trades:

                                                                                                                                                                                                                                                                                                                                                                                        # 保存权益曲线数据

                                                                                                                                                                                                                                                                                                                                                                                        # 绘制并保存权益曲线图
                                                                                                                                                                                                                                                                                                                                                                                        plt.figure(figsize=(12, 6))
plt.plot(self.report.portfolio_df.index, self.report.portfolio_df["equity"])
plt.title("组合价值曲线")
plt.xlabel("日期")
plt.ylabel("组合价值")
plt.grid(True)
plt.close()

                                                                                                                                                                                                                                                                                                                                                                                        # 3. (可选) 调用结果分析器生成更详细的可视化报告
                                                                                                                                                                                                                                                                                                                                                                                        try:
from backtest.results.result_analyzer import BacktestResultAnalyzer

                                                                                                                                                                                                                                                                                                                                                                                            except ImportError:
logger.warning("无法导入 BacktestResultAnalyzer，跳过详细报告生成。")
                                                                                                                                                                                                                                                                                                                                                                                                except Exception as e:
logger.error(f"生成详细分析报告时出错: {e}")

return report_dir
