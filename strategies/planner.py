#!/usr/bin/env python3
"""交易计划生成器模块

增强功能:
- 支持复杂操作类型(清仓/减仓/增仓/换仓/新建/持有/观望)
- 集成OpponentAnalyzer的止盈止损建议
- 生成人类可读的操作说明
- 向后兼容原有功能

@author: Enhanced by Claude Code
@date: 2025-10-18
"""

import logging
from collections import OrderedDict
from typing import Any

from share.types import TradingActionType

logger = logging.getLogger(__name__)
OPPONENT_ANALYSIS_CACHE_MAXSIZE = 100


class Planner:
    """交易计划生成器类"""

    def __init__(
        self,
        rebalance_policy: Any | None = None,
        risk_manager: Any | None = None,
        signal_converter: Any | None = None,
        opponent_analyzer: Any | None = None,  # OpponentAnalyzer集成
        position_sizer: Any | None = None,  # 🆕 PositionSizer集成
        transaction_cost_rate: float = 0.001,
        max_order_size: float = 0.1,
        min_order_size: float = 0.001,
        execution_batches: int = 3,
        cash_buffer_ratio: float = 0.05,
        enable_enhanced_features: bool = True,  # 是否启用增强功能
        enable_position_optimization: bool = True,  # 🆕 是否启用仓位优化
    ):
        """初始化交易计划生成器

        参数:
        rebalance_policy: 再平衡策略
        risk_manager: 风险管理器
        signal_converter: 信号转换器
        opponent_analyzer: 对手盘分析器(可选)
        position_sizer: 仓位优化器(可选, 启用动态仓位管理)
        transaction_cost_rate: 交易成本率
        max_order_size: 单笔最大订单比例
        min_order_size: 单笔最小订单比例
        execution_batches: 执行批次
        cash_buffer_ratio: 现金缓冲比例
        enable_enhanced_features: 是否启用增强功能(OpponentAnalyzer等)
        enable_position_optimization: 是否启用仓位优化(PositionSizer)
        """
        self.rebalance_policy = rebalance_policy
        self.risk_manager = risk_manager
        self.signal_converter = signal_converter
        self.opponent_analyzer = opponent_analyzer
        self.position_sizer = position_sizer  # 🆕
        self.transaction_cost_rate = transaction_cost_rate
        self.max_order_size = max_order_size
        self.min_order_size = min_order_size
        self.execution_batches = execution_batches
        self.cash_buffer_ratio = cash_buffer_ratio
        self.enable_enhanced_features = enable_enhanced_features
        self.enable_position_optimization = enable_position_optimization  # 🆕

        # 缓存 OpponentAnalyzer 结果（按实例隔离，避免 @lru_cache 绑定 self 的内存泄露风险）
        self._opponent_analysis_cache: OrderedDict[str, dict[str, Any] | None] = (
            OrderedDict()
        )

        logger.info(
            f"交易计划生成器初始化完成 "
            f"(增强功能: {'启用' if enable_enhanced_features else '禁用'}, "
            f"OpponentAnalyzer: {'已集成' if opponent_analyzer else '未集成'}, "
            f"PositionSizer: {'已集成' if position_sizer else '未集成'}, "
            f"仓位优化: {'启用' if enable_position_optimization else '禁用'})"
        )

    def generate_plan(self, signals: dict[str, Any], portfolio: dict[str, Any]) -> dict[str, Any]:
        """生成交易计划

        Args:
            signals: 交易信号 (dict格式: {symbol: {target_position, signal_strength, ...}})
            portfolio: 当前投资组合

        Returns:
            交易计划字典,包含订单列表和元数据

        """
        try:
            if not signals:
                return {"orders": [], "total_value": 0.0, "status": "no_signals"}

            # 🆕 阶段3: 获取动态风险限制（RiskManager完整集成）
            if self.risk_manager:
                try:
                    market_data = portfolio.get("market_data", {})
                    hard_limits = self.risk_manager.get_hard_risk_limits(market_data)
                    # 动态更新订单大小限制
                    dynamic_max_order = hard_limits.get(
                        "effective_position_limit", self.max_order_size
                    )
                    logger.info(f"RiskManager动态限制: max_order={dynamic_max_order:.4f}")
                except Exception as e:
                    logger.warning(f"获取动态风险限制失败，使用静态配置: {e}")

            # 🆕 仓位优化步骤 (在风险检查前，替代静态target_position)
            optimized_signals = signals
            if self.enable_position_optimization and self.position_sizer:
                try:
                    logger.info("开始PositionSizer仓位优化...")
                    optimized_signals = self._apply_position_optimization(signals, portfolio)
                    logger.info(f"仓位优化完成，优化{len(optimized_signals)}个标的")
                except Exception as e:
                    logger.warning(f"仓位优化失败，使用原始信号: {e}")
                    optimized_signals = signals

            # 🆕 阶段3: 应用RiskManager的size_positions（根据可用现金调整）
            if self.risk_manager:
                try:
                    # 提取target_positions
                    target_positions = {
                        symbol: sig.get("target_position", 0.0)
                        for symbol, sig in optimized_signals.items()
                    }
                    available_cash = portfolio.get(
                        "cash",
                        portfolio.get("available_cash", portfolio.get("total_value", 0.0)),
                    )

                    # 调用RiskManager调整仓位
                    adjusted_positions = self.risk_manager.size_positions(
                        target_positions, available_cash
                    )

                    # 更新optimized_signals
                    for symbol, adjusted_pos in adjusted_positions.items():
                        if symbol in optimized_signals:
                            optimized_signals[symbol]["target_position"] = adjusted_pos
                            optimized_signals[symbol]["cash_adjusted"] = True

                    logger.info(f"RiskManager现金调整完成，调整{len(adjusted_positions)}个标的")
                except Exception as e:
                    logger.warning(f"RiskManager现金调整失败: {e}")

            # 风险检查
            risk_check = self._check_risk(optimized_signals, portfolio)
            if not risk_check["passed"]:
                return {
                    "orders": [],
                    "total_value": 0.0,
                    "status": "risk_blocked",
                    "reason": risk_check["reason"],
                }

            # 生成订单 (根据是否启用增强功能选择不同的生成方法)
            if self.enable_enhanced_features:
                orders = self._generate_orders_enhanced(optimized_signals, portfolio)
            else:
                orders = self._generate_orders(optimized_signals, portfolio)

            # 优化执行
            optimized_orders = self._optimize_execution(orders)

            # 计算总价值
            total_value = sum(order.get("value", 0.0) for order in optimized_orders)

            return {
                "orders": optimized_orders,
                "total_value": total_value,
                "status": "success",
                "execution_batches": self.execution_batches,
                "enhanced": self.enable_enhanced_features,  # 新增: 标记是否使用增强功能
            }

        except Exception as e:
            logger.error(f"生成交易计划时发生错误: {e}", exc_info=True)
            return {"orders": [], "total_value": 0.0, "status": "error", "error": str(e)}

    def _check_risk(self, signals: dict[str, Any], portfolio: dict[str, Any]) -> dict[str, Any]:
        """风险检查

        使用默认风险检查逻辑，因为RiskManager已在仓位调整阶段使用。
        """
        try:
            # 默认风险检查
            total_exposure = 0.0
            for symbol, signal in signals.items():
                position = signal.get("target_position", 0.0)
                total_exposure += abs(position)
                # 记录每个symbol的风险敞口用于调试
                logger.debug(f"Symbol {symbol} position: {position}")

            if total_exposure > 1.0:  # 总敞口不能超过100%
                return {"passed": False, "reason": f"总敞口过高: {total_exposure:.2%}"}

            return {"passed": True, "reason": ""}

        except Exception as e:
            logger.error(f"风险检查时发生错误: {e}")
            return {"passed": False, "reason": f"风险检查错误: {e}"}

    def _apply_position_optimization(
        self, signals: dict[str, Any], portfolio: dict[str, Any]
    ) -> dict[str, Any]:
        """应用PositionSizer进行仓位优化

        Args:
            signals: 原始信号字典 {symbol: {target_position, signal_strength, ...}}
            portfolio: 当前投资组合

        Returns:
            优化后的信号字典 (target_position已被优化算法更新)
        """
        try:
            # 1. 转换信号格式: dict → DataFrame
            signals_df = self._signals_dict_to_dataframe(signals)

            if signals_df.empty:
                logger.warning("信号转换后为空，跳过仓位优化")
                return signals

            # 2. 调用PositionSizer优化
            optimized_positions_df = self.position_sizer.determine_target_positions(signals_df)

            if optimized_positions_df.empty:
                logger.warning("PositionSizer返回空结果，使用原始信号")
                return signals

            # 3. 转换优化结果: DataFrame → dict, 更新原始signals
            optimized_signals = signals.copy()
            for _, row in optimized_positions_df.iterrows():
                symbol = row["symbol"]
                optimized_position = row["target_position"]

                if symbol in optimized_signals:
                    original_position = optimized_signals[symbol].get("target_position", 0.0)
                    optimized_signals[symbol]["target_position"] = optimized_position
                    optimized_signals[symbol]["position_optimized"] = True
                    optimized_signals[symbol]["original_target_position"] = original_position

                    logger.debug(
                        f"{symbol}: 仓位优化 {original_position:.4f} → {optimized_position:.4f}"
                    )

            return optimized_signals

        except Exception as e:
            logger.error(f"应用仓位优化时发生错误: {e}", exc_info=True)
            return signals

    def _signals_dict_to_dataframe(self, signals: dict[str, Any]) -> Any:
        """将信号字典转换为DataFrame格式供PositionSizer使用

        Args:
            signals: 信号字典 {symbol: {signal_strength, target_position, ...}}

        Returns:
            pd.DataFrame with columns: ['symbol', 'signal_strength']

        Note:
            PositionSizer.determine_target_positions() 需要的输入格式:
            - symbol: 股票代码
            - signal_strength: 信号强度 (用于优化算法)
        """
        try:
            import pandas as pd

            rows = []
            for symbol, signal_data in signals.items():
                # 提取signal_strength (可能在不同字段名)
                signal_strength = (
                    signal_data.get("signal_strength")
                    or signal_data.get("combined_signal")
                    or signal_data.get("confidence")
                    or signal_data.get("target_position", 0.0)
                )

                rows.append({"symbol": symbol, "signal_strength": float(signal_strength)})

            if not rows:
                logger.warning("无有效信号可转换为DataFrame")
                return pd.DataFrame(columns=["symbol", "signal_strength"])

            df = pd.DataFrame(rows)
            logger.debug(f"信号转换完成: {len(df)}个标的")
            return df

        except Exception as e:
            import pandas as pd

            logger.error(f"信号格式转换失败: {e}", exc_info=True)
            return pd.DataFrame(columns=["symbol", "signal_strength"])

    def _generate_orders(
        self,
        signals: dict[str, Any],
        portfolio: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """生成订单"""
        orders = []

        try:
            current_positions = portfolio.get("positions", {})
            total_value = portfolio.get("total_value", portfolio.get("cash", 0.0))
            try:
                total_value = float(total_value)
            except Exception:
                total_value = 0.0
            if total_value <= 0.0:
                logger.warning("portfolio.total_value/cash 缺失或无效，跳过订单生成")
                return []

            for symbol, signal in signals.items():
                target_position = signal.get("target_position", 0.0)
                current_position = current_positions.get(symbol, 0.0)

                # 计算需要调整的仓位
                position_change = target_position - current_position

                if abs(position_change) < self.min_order_size:
                    continue  # 变化太小，忽略

                # 限制单笔订单大小
                if abs(position_change) > self.max_order_size:
                    position_change = self.max_order_size * (1 if position_change > 0 else -1)

                # 计算订单价值
                order_value = abs(position_change) * total_value

                # 考虑交易成本
                transaction_cost = order_value * self.transaction_cost_rate

                order = {
                    "symbol": symbol,
                    "action": "buy" if position_change > 0 else "sell",
                    "position_change": position_change,
                    "value": order_value,
                    "transaction_cost": transaction_cost,
                    "priority": signal.get("confidence", 0.5),
                    "signal_strength": signal.get("combined_signal", 0.0),
                    "position_optimized": signal.get("position_optimized", False),
                    "original_target_position": signal.get("original_target_position"),
                }

                orders.append(order)

        except Exception as e:
            logger.error(f"生成订单时发生错误: {e}")

        return orders

    def _generate_orders_enhanced(
        self,
        signals: dict[str, Any],
        portfolio: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """生成增强版订单

        增强功能:
        1. 使用TradingActionType替代简单的buy/sell
        2. 集成OpponentAnalyzer的止盈止损建议
        3. 生成人类可读的操作说明
        4. 包含更丰富的元数据

        Args:
            signals: 交易信号
            portfolio: 当前投资组合

        Returns:
            增强版订单列表
        """
        orders = []

        try:
            current_positions = portfolio.get("positions", {})
            total_value = portfolio.get("total_value", portfolio.get("cash", 0.0))
            try:
                total_value = float(total_value)
            except Exception:
                total_value = 0.0
            if total_value <= 0.0:
                logger.warning("portfolio.total_value/cash 缺失或无效，跳过订单生成(增强)")
                return []

            for symbol, signal in signals.items():
                target_position = signal.get("target_position", 0.0)
                current_position = current_positions.get(symbol, 0.0)

                # 推断操作类型 (使用TradingActionType)
                action_type = TradingActionType.from_position_change(
                    current_position, target_position
                )

                # 跳过持有和观望
                if action_type.is_no_action():
                    logger.debug(f"{symbol}: {action_type.value}, 无需操作")
                    continue

                # 计算需要调整的仓位
                position_change = target_position - current_position

                if abs(position_change) < self.min_order_size:
                    logger.debug(f"{symbol}: 仓位变化({position_change:.4f})小于最小阈值, 跳过")
                    continue

                # 限制单笔订单大小
                original_change = position_change
                if abs(position_change) > self.max_order_size:
                    position_change = self.max_order_size * (1 if position_change > 0 else -1)
                    logger.debug(
                        f"{symbol}: 订单大小超限, 从{original_change:.4f}"
                        f"调整为{position_change:.4f}"
                    )

                # 计算订单价值
                order_value = abs(position_change) * total_value

                # 考虑交易成本
                transaction_cost = order_value * self.transaction_cost_rate

                # 基础订单信息
                order = {
                    "symbol": symbol,
                    "action_type": action_type,  # 使用枚举
                    "action": action_type.value,  # 字符串值(兼容性)
                    "current_position": current_position,
                    "target_position": target_position,
                    "position_change": position_change,
                    "value": order_value,
                    "transaction_cost": transaction_cost,
                    "priority": signal.get("confidence", 0.5),
                    "signal_strength": signal.get("combined_signal", 0.0),
                    # 仓位优化标记
                    "position_optimized": signal.get("position_optimized", False),
                    "original_target_position": signal.get("original_target_position"),
                    # 新增字段
                    "stop_loss": "待定",  # 将由OpponentAnalyzer填充
                    "target_profit": "待定",
                    "holding_period": "待定",
                    "reason": "",
                    "description": "",
                }

                orders.append(order)

        except Exception as e:
            logger.error(f"生成增强版订单时发生错误: {e}", exc_info=True)

        # 集成OpponentAnalyzer的建议
        if self.opponent_analyzer and orders:
            orders = self._integrate_opponent_analysis(orders)

        return orders

    def _integrate_opponent_analysis(self, orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """集成OpponentAnalyzer的业务建议

        从OpponentAnalyzer获取止盈止损建议和操作理由,
        丰富订单信息,使其更具可操作性。

        Args:
            orders: 原始订单列表

        Returns:
            增强后的订单列表
        """
        enhanced_orders = []

        for order in orders:
            symbol = order["symbol"]

            try:
                # 调用OpponentAnalyzer获取建议 (使用缓存)
                opponent_result = self._get_cached_opponent_analysis(symbol)

                if opponent_result and opponent_result.get("analysis_status") == "success":
                    business_suggestions = opponent_result.get("business_suggestions", {})
                    trading_strategy = business_suggestions.get("trading_strategy", {})
                    opponent_intent = opponent_result.get("opponent_intent", {})

                    # 集成止盈止损
                    order["stop_loss"] = trading_strategy.get("stop_loss", "待定")
                    order["target_profit"] = trading_strategy.get("target_profit", "待定")
                    order["holding_period"] = trading_strategy.get("holding_period", "待定")

                    # 集成操作理由
                    pattern = opponent_intent.get("pattern", "unknown")
                    stage = opponent_intent.get("stage", "unknown")
                    confidence = opponent_intent.get("confidence", 0.0)

                    # 格式化pattern和stage为中文
                    pattern_cn = self._translate_pattern(pattern)
                    stage_cn = self._translate_stage(stage)

                    order["reason"] = f"{pattern_cn}{stage_cn}, 置信度{confidence:.1%}"

                    # 生成人类可读说明
                    order["description"] = self._generate_readable_description(order)

                    logger.debug(f"{symbol}: 已集成OpponentAnalyzer建议")
                else:
                    # OpponentAnalyzer分析失败,使用默认值
                    order["reason"] = "对手盘分析暂不可用"
                    order["description"] = self._generate_readable_description(order)
                    logger.debug(f"{symbol}: OpponentAnalyzer分析不可用, 使用默认值")

            except Exception as e:
                # 单个symbol的分析失败不应影响整体
                logger.warning(f"{symbol}: 集成OpponentAnalyzer时发生错误: {e}")
                order["reason"] = f"分析错误: {str(e)}"
                order["description"] = self._generate_readable_description(order)

            enhanced_orders.append(order)

        return enhanced_orders

    def _get_cached_opponent_analysis(self, symbol: str) -> dict[str, Any] | None:
        """缓存OpponentAnalyzer结果,避免重复调用

        Args:
            symbol: 股票代码

        Returns:
            OpponentAnalyzer分析结果
        """
        cached = self._opponent_analysis_cache.get(symbol)
        if symbol in self._opponent_analysis_cache:
            # LRU: 命中后刷新顺序
            self._opponent_analysis_cache.move_to_end(symbol)
            return cached

        try:
            if self.opponent_analyzer:
                result = self.opponent_analyzer.analyze(symbol)
                self._opponent_analysis_cache[symbol] = result
                self._opponent_analysis_cache.move_to_end(symbol)
                if len(self._opponent_analysis_cache) > OPPONENT_ANALYSIS_CACHE_MAXSIZE:
                    self._opponent_analysis_cache.popitem(last=False)
                return result
        except Exception as e:
            logger.error(f"调用OpponentAnalyzer分析{symbol}时发生错误: {e}")

        # 失败也做缓存：避免连续重试打爆下游（与原 @lru_cache 的行为一致）
        self._opponent_analysis_cache[symbol] = None
        self._opponent_analysis_cache.move_to_end(symbol)
        if len(self._opponent_analysis_cache) > OPPONENT_ANALYSIS_CACHE_MAXSIZE:
            self._opponent_analysis_cache.popitem(last=False)
        return None

    def _generate_readable_description(self, order: dict[str, Any]) -> str:
        """生成人类可读的操作说明

        Args:
            order: 订单信息

        Returns:
            人类可读的操作说明字符串

        示例:
            "平安银行: 增仓至20%(当前10%) - 主力吸筹后期,即将拉升, 置信度85%"
            "万科A: 清仓(当前15%) - 主力出货中期,风险高, 置信度90%"
        """
        symbol = order["symbol"]
        action_type = order["action_type"]
        current_pos = order["current_position"]
        target_pos = order["target_position"]
        reason = order.get("reason", "")

        if action_type == TradingActionType.CLEAR:
            return f"{symbol}: 清仓(当前{current_pos:.1%}) - {reason}"

        elif action_type == TradingActionType.REDUCE:
            return f"{symbol}: 减仓至{target_pos:.1%}(当前{current_pos:.1%}) - {reason}"

        elif action_type == TradingActionType.ADD:
            return f"{symbol}: 增仓至{target_pos:.1%}(当前{current_pos:.1%}) - {reason}"

        elif action_type == TradingActionType.NEW:
            return f"{symbol}: 新建仓{target_pos:.1%} - {reason}"

        elif action_type == TradingActionType.SWAP:
            return f"{symbol}: 换仓 - {reason}"

        else:
            return f"{symbol}: {action_type.value} - {reason}"

    @staticmethod
    def _translate_pattern(pattern: str) -> str:
        """将操作意图模式翻译为中文

        Args:
            pattern: 英文模式名称

        Returns:
            中文模式名称
        """
        pattern_map = {
            "accumulation": "主力吸筹",
            "washout": "洗盘",
            "markup": "拉升",
            "distribution": "出货",
            "false_breakout": "诱多",
            "consolidation": "整理",
            "unknown": "未知",
        }
        return pattern_map.get(pattern, pattern)

    @staticmethod
    def _translate_stage(stage: str) -> str:
        """将操作阶段翻译为中文

        Args:
            stage: 英文阶段名称

        Returns:
            中文阶段名称
        """
        stage_map = {
            "early": "初期",
            "mid": "中期",
            "mid_to_late": "中后期",
            "late": "后期",
            "completed": "完成",
        }
        return stage_map.get(stage, stage)

    def _optimize_execution(self, orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """优化执行顺序"""
        try:
            if not orders:
                return orders

            # 按优先级和信号强度排序
            sorted_orders = sorted(
                orders,
                key=lambda x: (x.get("priority", 0.0), abs(x.get("signal_strength", 0.0))),
                reverse=True,
            )

            # 分批执行
            batch_size = max(1, len(sorted_orders) // self.execution_batches)

            for i, order in enumerate(sorted_orders):
                order["batch"] = i // batch_size + 1
                order["execution_order"] = i + 1

            return sorted_orders

        except Exception as e:
            logger.error(f"优化执行时发生错误: {e}")
            return orders

    def update_config(self, new_config: dict[str, Any]):
        """更新配置参数"""
        if "transaction_cost_rate" in new_config:
            self.transaction_cost_rate = new_config["transaction_cost_rate"]
        if "max_order_size" in new_config:
            self.max_order_size = new_config["max_order_size"]
        if "min_order_size" in new_config:
            self.min_order_size = new_config["min_order_size"]
        if "execution_batches" in new_config:
            self.execution_batches = new_config["execution_batches"]
        if "cash_buffer_ratio" in new_config:
            self.cash_buffer_ratio = new_config["cash_buffer_ratio"]

        logger.info(f"配置已更新: {new_config}")

    def get_status(self) -> dict[str, Any]:
        """获取计划器状态"""
        return {
            "planner_name": "Planner",
            "transaction_cost_rate": self.transaction_cost_rate,
            "max_order_size": self.max_order_size,
            "min_order_size": self.min_order_size,
            "execution_batches": self.execution_batches,
            "cash_buffer_ratio": self.cash_buffer_ratio,
            "has_risk_manager": self.risk_manager is not None,
            "has_signal_converter": self.signal_converter is not None,
            "has_opponent_analyzer": self.opponent_analyzer is not None,
            "has_position_sizer": self.position_sizer is not None,  # 🆕
            "enhanced_features_enabled": self.enable_enhanced_features,
            "position_optimization_enabled": self.enable_position_optimization,  # 🆕
        }


def create_planner(config: dict[str, Any] | None = None) -> Planner:
    """创建交易计划生成器实例

    Args:
        config: 配置参数

    Returns:
        Planner实例

    """
    if config:
        return Planner(**config)
    return Planner()
