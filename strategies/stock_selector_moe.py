#!/usr/bin/env python3
"""股票选择器模块

基于多种因子和策略选择合适的股票进行投资
支持传统规则选股和MoE智能选股两种模式
"""

import uuid
from datetime import datetime
from typing import Any

import pandas as pd

from strategies.fundamental_analyzer import FundamentalAnalyzer
from zcore.indicators.technical_indicator_calculator import TechnicalIndicatorCalculator
from zinfra.logging.log_config import get_logger
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService

# MoE组件导入
try:
    from .moe.moe_coordinator import MoECoordinator, MoEDecision
    MOE_AVAILABLE = True
except ImportError:
    MOE_AVAILABLE = False

# 审计追踪
try:
    from zinfra.base.audit import AuditLogger
    AUDIT_AVAILABLE = True
except ImportError:
    AUDIT_AVAILABLE = False

logger = get_logger(__name__)


class StockSelector:
    """股票选择器类

    支持传统规则选股和MoE智能选股两种模式
    MoE模式下使用专家模型和门控网络进行智能选股
    """

    def __init__(self, config: dict[str, Any] | None = None):
        """初始化股票选择器

        Args:
            config: 配置参数字典

        """
        self.config = config or {}
        self.min_market_cap = self.config.get("min_market_cap", 1000000000)  # 10亿
        self.max_pe_ratio = self.config.get("max_pe_ratio", 30)
        self.min_roe = self.config.get("min_roe", 0.1)  # 10%
        self.min_dividend_yield = self.config.get("min_dividend_yield", 0.02)  # 2%

        # 初始化分析器
        self.fundamental_analyzer = FundamentalAnalyzer()
        self.tech_calculator = TechnicalIndicatorCalculator()
        self.market_judge = MarketEnvJudgeService()

        # MoE配置
        self.use_moe = self.config.get("use_moe", False) and MOE_AVAILABLE
        self.moe_coordinator = None
        self.moe_rollout_percentage = self.config.get(
            "moe_rollout_percentage", 0.0,
        )  # 灰度发布百分比

        # 初始化MoE协调器
        if self.use_moe:
            self._initialize_moe_coordinator()

        # 审计日志
        self.audit_logger = None
        if AUDIT_AVAILABLE:
            try:
                self.audit_logger = AuditLogger()
            except Exception as e:
                logger.warning(f"审计日志初始化失败: {e}")

        # 股票池
        self.stock_pool = None

        # 选股历史和性能统计
        self.selection_history: list[dict[str, Any]] = []
        self.performance_stats = {
            "total_selections": 0,
            "moe_selections": 0,
            "traditional_selections": 0,
            "total_duration": 0.0,
            "avg_duration": 0.0,
            "error_count": 0,
            "last_selection_count": 0,
        }

        logger.info(f"股票选择器初始化完成 [MoE模式: {self.use_moe}]")

    def _initialize_moe_coordinator(self):
        """初始化MoE协调器"""
        try:
            if not MOE_AVAILABLE:
                logger.warning("MoE模块不可用，无法初始化MoE协调器")
                return

            moe_config = self.config.get("moe_config", {})
            moe_config.update({
                "expert_types": ["stable", "trend", "opportunistic"],
                "gating_strategy": self.config.get("gating_strategy", "attention"),
                "enable_audit": True,
                "model_version": "1.0",
            })

            self.moe_coordinator = MoECoordinator(moe_config)
            logger.info("MoE协调器初始化成功")

        except Exception as e:
            logger.error(f"MoE协调器初始化失败: {e}")
            self.moe_coordinator = None
            self.use_moe = False

    def set_stock_pool(self, stock_pool: list[str]):
        """设置股票池

        Args:
            stock_pool: 股票代码列表

        """
        self.stock_pool = stock_pool
        logger.info(f"股票池已设置，包含 {len(stock_pool)} 只股票")

    def select_stocks(self, market_data: pd.DataFrame, trader_type: str = "stable") -> list[str]:
        """根据指定的交易员类型选择股票

        Args:
            market_data: 市场数据
            trader_type: 交易员类型 ('stable', 'trend', 'opportunistic')

        Returns:
            List[str]: 选中的股票代码列表

        """
        start_time = datetime.now()
        trace_id = generate_trace_id()

        try:
            if self.stock_pool is None:
                logger.warning("股票池未设置")
                return []

            # 判断是否使用MoE模式（支持灰度发布）
            should_use_moe = self._should_use_moe_for_selection(trace_id)

            if should_use_moe and self.moe_coordinator:
                logger.info(f"使用MoE架构选择股票 [trace_id={trace_id}]")
                selections = self._select_stocks_with_moe(market_data, trader_type, trace_id)
                self.performance_stats["moe_selections"] += 1
            else:
                logger.info(f"使用传统架构选择股票 [trace_id={trace_id}]")
                selections = self._select_stocks_traditional(market_data, trader_type, trace_id)
                self.performance_stats["traditional_selections"] += 1

            # 更新性能统计
            self._update_performance_stats(start_time, len(selections))

            # 记录选股历史
            self._record_selection_history(
                trader_type, selections, should_use_moe, trace_id, start_time,
            )

            # 审计选股过程
            self._audit_selection(
                trader_type, selections, market_data, should_use_moe, trace_id,
            )

            return selections

        except Exception as e:
            logger.error(f"选择股票时发生错误 [trace_id={trace_id}]: {e}")
            self.performance_stats["error_count"] += 1
            return []

    def _should_use_moe_for_selection(self, trace_id: str) -> bool:
        """判断是否应该使用MoE进行选股（灰度发布）"""
        if not self.use_moe or not self.moe_coordinator:
            return False

        if self.moe_rollout_percentage >= 100.0:
            return True

        if self.moe_rollout_percentage <= 0.0:
            return False

        # 基于trace_id的哈希进行灰度发布
        hash_value = hash(trace_id) % 100
        return hash_value < self.moe_rollout_percentage

    def _select_stocks_with_moe(
        self, market_data: pd.DataFrame, trader_type: str, trace_id: str,
    ) -> list[str]:
        """使用MoE架构选择股票

        Args:
            market_data: 市场数据
            trader_type: 交易员类型
            trace_id: 追踪ID

        Returns:
            List[str]: 选中的股票代码列表

        """
        try:
            # 获取候选股票池
            candidate_stocks = self._get_candidate_stocks(market_data, trace_id)
            if not candidate_stocks:
                logger.warning(f"没有候选股票 [trace_id={trace_id}]")
                return []

            selected_stocks = []

            # 对每只候选股票进行MoE决策
            for stock_code in candidate_stocks:
                try:
                    # 准备单只股票的数据
                    stock_data = self._prepare_stock_data(market_data, stock_code)

                    # 使用MoE协调器进行预测
                    moe_decision = self.moe_coordinator.predict(
                        stock_data=stock_data,
                        trader_type=trader_type,
                        trace_id=f"{trace_id}_{stock_code}",
                    )

                    # 根据MoE决策判断是否选择该股票
                    if self._should_select_stock(moe_decision, trader_type):
                        selected_stocks.append(stock_code)
                        logger.debug(
                            f"选择股票 {stock_code}: action={moe_decision.action}, "
                            f"confidence={moe_decision.confidence:.3f} [trace_id={trace_id}]",
                        )

                except Exception as e:
                    logger.error(f"处理股票 {stock_code} 时出错 [trace_id={trace_id}]: {e}")
                    continue

            logger.info(
                f"MoE选股完成: 候选{len(candidate_stocks)}只，选中{len(selected_stocks)}只 "
                f"[trader_type={trader_type}, trace_id={trace_id}]",
            )

            return selected_stocks

        except Exception as e:
            logger.error(f"MoE选股过程出错 [trace_id={trace_id}]: {e}")
            return []

    def _select_stocks_traditional(
        self, market_data: pd.DataFrame, trader_type: str, trace_id: str,
    ) -> list[str]:
        """使用传统架构选择股票

        Args:
            market_data: 市场数据
            trader_type: 交易员类型
            trace_id: 追踪ID

        Returns:
            List[str]: 选中的股票代码列表

        """
        try:
            # 判断市场环境
            market_env_result = self.market_judge.judge_market_state(market_data)

            # 将新版接口结果转换为旧版格式
            market_env = {
                "environment": market_env_result.environment.value,
                "confidence": market_env_result.confidence,
                "trend_direction": market_env_result.trend_direction.value,
                "volatility_state": market_env_result.volatility_state.value,
                "probability_distribution": {
                    k.value: v for k, v in market_env_result.probability_distribution.items()
                },
            }

            # 根据交易员类型选择股票
            if trader_type == "stable":
                return self._select_stable_stocks(market_env, trace_id)
            if trader_type == "trend":
                return self._select_trend_stocks(market_env, trace_id)
            if trader_type == "opportunistic":
                return self._select_opportunistic_stocks(market_env, trace_id)
            logger.error(f"未知的交易员类型: {trader_type} [trace_id={trace_id}]")
            return []

        except Exception as e:
            logger.error(f"传统选股过程出错 [trace_id={trace_id}]: {e}")
            return []

    def _get_candidate_stocks(self, market_data: pd.DataFrame, trace_id: str) -> list[str]:
        """获取候选股票池"""
        if self.stock_pool is None:
            logger.warning(f"股票池未设置 [trace_id={trace_id}]")
            return []

        # 基础筛选：剔除停牌、ST等股票
        candidate_stocks = []
        for stock_code in self.stock_pool:
            if stock_code in market_data.index:
                stock_info = market_data.loc[stock_code]
                # 简单筛选逻辑
                if (stock_info.get("volume", 0) > 0 and
                    not stock_code.startswith("ST") and
                    stock_info.get("close", 0) > 0):
                    candidate_stocks.append(stock_code)

        logger.debug(f"候选股票池: {len(candidate_stocks)}只 [trace_id={trace_id}]")
        return candidate_stocks

    def _prepare_stock_data(self, market_data: pd.DataFrame, stock_code: str) -> pd.DataFrame:
        """为单只股票准备数据"""
        if stock_code not in market_data.index:
            return pd.DataFrame()

        # 提取单只股票的数据
        stock_data = market_data.loc[[stock_code]].copy()
        return stock_data

    def _should_select_stock(self, moe_decision: "MoEDecision", trader_type: str) -> bool:
        """根据MoE决策判断是否选择股票"""
        # 基本条件：动作为买入且置信度足够高
        if moe_decision.action != "buy":
            return False

        # 根据交易员类型设置不同的置信度阈值
        confidence_thresholds = {
            "stable": 0.6,      # 稳定型要求较高置信度
            "trend": 0.5,       # 趋势型中等置信度
            "opportunistic": 0.4, # 机会型较低置信度
        }

        threshold = confidence_thresholds.get(trader_type, 0.5)
        return moe_decision.confidence >= threshold

    def _update_performance_stats(self, start_time: datetime, selection_count: int):
        """更新性能统计"""
        duration = (datetime.now() - start_time).total_seconds()
        self.performance_stats["total_selections"] += 1
        self.performance_stats["total_duration"] += duration
        self.performance_stats["avg_duration"] = (
            self.performance_stats["total_duration"] / self.performance_stats["total_selections"]
        )
        self.performance_stats["last_selection_count"] = selection_count

    def _record_selection_history(self, trader_type: str, selections: list[str],
                                 used_moe: bool, trace_id: str, start_time: datetime):
        """记录选股历史"""
        history_record = {
            "timestamp": start_time.isoformat(),
            "trader_type": trader_type,
            "selections": selections,
            "selection_count": len(selections),
            "used_moe": used_moe,
            "trace_id": trace_id,
            "duration": (datetime.now() - start_time).total_seconds(),
        }

        self.selection_history.append(history_record)

        # 保持历史记录在合理范围内
        if len(self.selection_history) > 1000:
            self.selection_history = self.selection_history[-500:]

    def _audit_selection(self, trader_type: str, selections: list[str],
                        market_data: pd.DataFrame, used_moe: bool, trace_id: str):
        """审计选股过程"""
        if not self.audit_logger:
            return

        audit_data = {
            "stage": "stock_selection",
            "trader_type": trader_type,
            "selection_count": len(selections),
            "selected_stocks": selections,
            "used_moe": used_moe,
            "market_data_shape": market_data.shape,
            "trace_id": trace_id,
            "timestamp": datetime.now().isoformat(),
        }

        try:
            self.audit_logger.log_selection(audit_data)
        except Exception as e:
            logger.error(f"审计日志记录失败 [trace_id={trace_id}]: {e}")

    def _select_stable_stocks(self, market_env: dict[str, Any], trace_id: str = None) -> list[str]:
        """选择稳健型股票"""
        try:
            selected_stocks = []
            for symbol in self.stock_pool:
                try:
                    # 获取基本面数据
                    fundamental_data = self.fundamental_analyzer.get_fundamental_data(symbol)
                    if fundamental_data is None or fundamental_data.empty:
                        continue

                    # 获取最新数据
                    latest_data = fundamental_data.iloc[-1]

                    # 基本面筛选条件
                    market_cap = latest_data.get("total_market_value", 0)
                    pe_ratio = latest_data.get("pe_ratio", 100)
                    roe = latest_data.get("avg_roe", 0)
                    dividend_yield = latest_data.get("dividend_yield", 0)

                    # 筛选条件
                    if (market_cap >= self.min_market_cap and
                        pe_ratio <= self.max_pe_ratio and
                        roe >= self.min_roe and
                        dividend_yield >= self.min_dividend_yield):
                        selected_stocks.append(symbol)

                except Exception as e:
                    logger.debug(f"处理股票 {symbol} 时发生错误 [trace_id={trace_id}]: {e}")
                    continue

            logger.info(
                f"稳健型股票选择完成，共选出 {len(selected_stocks)} 只股票 [trace_id={trace_id}]",
            )
            return selected_stocks[:20]  # 限制最多20只

        except Exception as e:
            logger.error(f"选择稳健型股票时发生错误 [trace_id={trace_id}]: {e}")
            return []

    def _select_trend_stocks(self, market_env: dict[str, Any], trace_id: str = None) -> list[str]:
        """选择趋势型股票"""
        try:
            selected_stocks = []
            for symbol in self.stock_pool:
                try:
                    # 获取技术指标
                    indicators = self.tech_calculator.calculate_indicators(symbol)

                    # 趋势型选股逻辑：关注技术指标和趋势
                    if (indicators.get("rsi", 50) > 30 and indicators.get("rsi", 50) < 70 and
                        indicators.get("macd_signal", 0) > 0 and
                        indicators.get("ma_trend", "neutral") == "up"):
                        selected_stocks.append(symbol)

                except Exception as e:
                    logger.error(f"计算股票 {symbol} 技术指标时出错 [trace_id={trace_id}]: {e}")
                    continue

            logger.info(f"趋势型选股完成，选中 {len(selected_stocks)} 只股票 [trace_id={trace_id}]")
            return selected_stocks[:20]

        except Exception as e:
            logger.error(f"选择趋势型股票时发生错误 [trace_id={trace_id}]: {e}")
            return []

    def _select_opportunistic_stocks(
        self, market_env: dict[str, Any], trace_id: str = None,
    ) -> list[str]:
        """选择机会型股票"""
        try:
            selected_stocks = []
            for symbol in self.stock_pool:
                try:
                    # 获取基本面数据
                    fundamentals = self.fundamental_analyzer.analyze(symbol)

                    # 机会型选股逻辑：寻找被低估的机会
                    if (fundamentals.get("pe_ratio", float("inf")) < 30 and
                        fundamentals.get("pb_ratio", float("inf")) < 3 and
                        fundamentals.get("roe", 0) > 0.08 and
                        fundamentals.get("growth_rate", 0) > 0.1):
                        selected_stocks.append(symbol)

                except Exception as e:
                    logger.error(f"分析股票 {symbol} 基本面时出错 [trace_id={trace_id}]: {e}")
                    continue

            logger.info(f"机会型选股完成，选中 {len(selected_stocks)} 只股票 [trace_id={trace_id}]")
            return selected_stocks[:20]

        except Exception as e:
            logger.error(f"选择机会型股票时发生错误 [trace_id={trace_id}]: {e}")
            return []

    def get_performance_report(self) -> dict[str, Any]:
        """获取选股性能报告"""
        return {
            "performance_stats": self.performance_stats.copy(),
            "recent_selections": self.selection_history[-10:] if self.selection_history else [],
            "moe_coordinator_stats": (
                self.moe_coordinator.get_performance_report()
                if self.moe_coordinator else None
            ),
        }

    def update_moe_rollout_percentage(self, percentage: float):
        """更新MoE灰度发布比例"""
        if 0.0 <= percentage <= 100.0:
            self.moe_rollout_percentage = percentage
            logger.info(f"MoE灰度发布比例更新为: {percentage}%")
        else:
            logger.error(f"无效的灰度发布比例: {percentage}")

    def update_config(self, new_config: dict[str, Any]):
        """更新配置参数"""
        self.config.update(new_config)
        self.min_market_cap = self.config.get("min_market_cap", self.min_market_cap)
        self.max_pe_ratio = self.config.get("max_pe_ratio", self.max_pe_ratio)
        self.min_roe = self.config.get("min_roe", self.min_roe)
        self.min_dividend_yield = self.config.get("min_dividend_yield", self.min_dividend_yield)
        self.use_moe = self.config.get("use_moe", self.use_moe)
        logger.info(f"配置已更新: {new_config}")

    def get_status(self) -> dict[str, Any]:
        """获取选择器状态"""
        return {
            "selector_name": "StockSelector",
            "config": self.config,
            "stock_pool_size": len(self.stock_pool) if self.stock_pool else 0,
            "use_moe": self.use_moe,
        }


def generate_trace_id() -> str:
    """生成追踪ID"""
    return str(uuid.uuid4())[:8]


def create_stock_selector(config: dict[str, Any] | None = None) -> StockSelector:
    """创建股票选择器实例的工厂函数"""
    return StockSelector(config)
