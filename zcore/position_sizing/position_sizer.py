#!/usr/bin/env python3
"""统一仓位定尺器

根据多输入决定最终仓位，集成风险管理、环境策略和组合优化。
支持均值方差优化、风险平价等多种组合优化算法。
"""

import logging

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from zcore.domain.trading_context import TradingContext


class PositionSizer:
    """统一仓位定尺器，根据多输入决定最终仓位。

    集成功能：
    - 风险管理器：提供风险限制和仓位验证
    - 环境策略：根据市场环境调整仓位
    - 组合优化：实现均值方差优化、风险平价等算法
    """

    def __init__(self, risk_manager, env_policy, context: TradingContext):
        """初始化 PositionSizer.

        Args:
            risk_manager: 风险管理器实例
            env_policy: 环境策略实例
            context: 交易上下文实例

        """
        self.risk_manager = risk_manager
        self.env_policy = env_policy
        self.context = context
        self.logger = logging.getLogger(__name__)

        # 组合优化参数
        # 可选: "mean_variance", "risk_parity", "equal_weight"
        self.optimization_method = "mean_variance"
        self.risk_aversion = 1.0  # 风险厌恶系数
        self.min_weight = 0.0  # 最小权重
        self.max_weight = 0.3  # 最大权重

    def determine_target_positions(self, raw_signals: pd.DataFrame) -> pd.DataFrame:
        """根据原始信号、风险限制和环境策略，计算最终的目标仓位。

        Args:
            raw_signals (pd.DataFrame): 策略生成的原始信号，包含 'symbol' 和 'signal_strength'

        Returns:
            pd.DataFrame: 包含 'symbol' 和 'target_position' 的最终仓位 DataFrame

        """
        try:
            # 1. 获取环境调整因子
            adjustment_factor = self.env_policy.get_adjustment_factor()
            self.logger.info(f"环境调整因子: {adjustment_factor}")

            # 2. 应用调整因子到原始信号
            adjusted_signals = raw_signals.copy()
            adjusted_signals["adjusted_strength"] = (
                adjusted_signals["signal_strength"] * adjustment_factor
            )

            # 3. 转换为字典格式以供风险模型使用
            signal_dict = adjusted_signals.set_index("symbol")["adjusted_strength"].to_dict()

            # 4. 获取现金口径（避免隐含的“100000 基准现金”导致口径脑裂）
            cash_value = 0.0
            try:
                cfg = getattr(self.context, "config", {}) or {}
                if isinstance(cfg, dict):
                    cash_value = float(
                        cfg.get("available_cash")
                        or cfg.get("cash")
                        or cfg.get("total_value")
                        or cfg.get("initial_capital")
                        or 0.0
                    )
            except Exception:
                cash_value = 0.0

            # 5. 获取风险模型建议的仓位（无现金口径时降级为不做现金缩放）
            if cash_value > 0.0:
                risk_adjusted_positions = self.risk_manager.size_positions(
                    signal_dict, cash_value
                )
                # 6. 使用交易上下文进一步调整仓位
                final_positions = self.context.size_positions(risk_adjusted_positions, cash_value)
            else:
                self.logger.warning("cash_value 缺失/无效，跳过 cash-based sizing（legacy）")
                risk_adjusted_positions = signal_dict
                final_positions = risk_adjusted_positions

            # 7. 组合优化逻辑
            optimized_positions = self._apply_portfolio_optimization(
                final_positions,
                adjusted_signals,
            )

            # 8. 转换为DataFrame格式
            final_positions_df = pd.DataFrame(
                list(optimized_positions.items()),
                columns=["symbol", "target_position"],
            )

            self.logger.info(f"最终仓位计算完成，共{len(final_positions_df)}个标的")
            return final_positions_df[["symbol", "target_position"]]

        except Exception as e:
            self.logger.error(f"仓位计算失败: {e}", exc_info=True)
            # 返回空仓位作为安全回退
            return pd.DataFrame(columns=["symbol", "target_position"])

    def _apply_portfolio_optimization(
        self,
        positions: dict[str, float],
        signals: pd.DataFrame,
    ) -> dict[str, float]:
        """应用组合优化算法调整仓位。

        Args:
            positions: 初始仓位字典
            signals: 调整后的信号数据

        Returns:
            优化后的仓位字典

        """
        try:
            if len(positions) <= 1:
                return positions

            symbols = list(positions.keys())
            weights = np.array(list(positions.values()))

            # 归一化权重
            total_weight = np.sum(np.abs(weights))
            if total_weight > 0:
                weights = weights / total_weight

            # 根据优化方法选择算法
            if self.optimization_method == "mean_variance":
                optimized_weights = self._mean_variance_optimization(symbols, weights, signals)
            elif self.optimization_method == "risk_parity":
                optimized_weights = self._risk_parity_optimization(symbols, weights)
            elif self.optimization_method == "equal_weight":
                optimized_weights = self._equal_weight_optimization(symbols)
            else:
                self.logger.warning(f"未知优化方法: {self.optimization_method}，使用原始权重")
                optimized_weights = weights

            # 重新缩放到原始总权重
            if total_weight > 0:
                optimized_weights = optimized_weights * total_weight

            # 构建优化后的仓位字典
            optimized_positions = dict(zip(symbols, optimized_weights, strict=False))

            self.logger.info(f"组合优化完成，方法: {self.optimization_method}")
            return optimized_positions

        except Exception as e:
            self.logger.error(f"组合优化失败: {e}", exc_info=True)
            return positions

    def _mean_variance_optimization(
        self,
        symbols: list,
        weights: np.ndarray,
        signals: pd.DataFrame,
    ) -> np.ndarray:
        """均值方差优化算法。

        Args:
            symbols: 标的代码列表
            weights: 初始权重
            signals: 信号数据

        Returns:
            优化后的权重数组

        """
        try:
            n_assets = len(symbols)

            # 构建预期收益向量（基于信号强度）
            expected_returns = np.zeros(n_assets)
            for i, symbol in enumerate(symbols):
                signal_row = signals[signals["symbol"] == symbol]
                if not signal_row.empty:
                    expected_returns[i] = signal_row["adjusted_strength"].iloc[0]

            # 构建协方差矩阵（简化版，使用对角矩阵）
            # 在实际应用中，应该使用历史价格数据计算真实协方差
            volatility = 0.2  # 假设年化波动率20%
            correlation = 0.3  # 假设资产间相关性30%
            cov_matrix = np.full((n_assets, n_assets), correlation * volatility**2)
            np.fill_diagonal(cov_matrix, volatility**2)

            # 目标函数：最大化 expected_return - 0.5 * risk_aversion * variance
            def objective(w):
                portfolio_return = np.dot(w, expected_returns)
                portfolio_variance = np.dot(w, np.dot(cov_matrix, w))
                return -(portfolio_return - 0.5 * self.risk_aversion * portfolio_variance)

            # 约束条件
            constraints = [{"type": "eq", "fun": lambda w: np.sum(w) - 1.0}]  # 权重和为1

            # 边界条件
            bounds = [(self.min_weight, self.max_weight) for _ in range(n_assets)]

            # 优化求解
            result = minimize(
                objective,
                weights,
                method="SLSQP",
                bounds=bounds,
                constraints=constraints,
            )

            if result.success:
                return result.x
            self.logger.warning("均值方差优化失败，使用原始权重")
            return weights

        except Exception as e:
            self.logger.error(f"均值方差优化计算失败: {e}")
            return weights

    def _risk_parity_optimization(self, symbols: list, weights: np.ndarray) -> np.ndarray:
        """风险平价优化算法（简化版）

        NOTE: 这是简化的风险平价实现，使用等权重分配。

        完整的基于波动率的风险平价实现请使用:
        - zcore.position_sizing.sizer_engines.RiskParityPositionSizer
        - 该实现基于历史波动率计算权重 (w_i ∝ 1/vol_i)

        简化版适用场景:
        - 无历史价格数据时的快速估算
        - 作为基准参考
        - 测试和调试

        完整版适用场景:
        - 有充足历史数据时
        - 需要精确风险平价时
        - 生产环境

        Args:
            symbols: 标的代码列表
            weights: 初始权重

        Returns:
            优化后的权重数组

        """
        try:
            n_assets = len(symbols)

            # 简化的风险平价：等权重分配
            # 在实际应用中，应该基于资产的风险贡献度进行分配
            equal_weights = np.ones(n_assets) / n_assets

            # 保持原始权重的符号（多头/空头方向）
            signs = np.sign(weights)
            risk_parity_weights = equal_weights * signs

            self.logger.info("应用风险平价优化（简化版-等权重）")
            return risk_parity_weights

        except Exception as e:
            self.logger.error(f"风险平价优化计算失败: {e}")
            return weights

    def _equal_weight_optimization(self, symbols: list) -> np.ndarray:
        """等权重优化算法。

        Args:
            symbols: 标的代码列表

        Returns:
            等权重数组

        """
        n_assets = len(symbols)
        return np.ones(n_assets) / n_assets

    def set_optimization_method(self, method: str, **kwargs):
        """设置组合优化方法和参数。

        Args:
            method: 优化方法 ("mean_variance", "risk_parity", "equal_weight")
            **kwargs: 优化参数

        """
        self.optimization_method = method

        if "risk_aversion" in kwargs:
            self.risk_aversion = kwargs["risk_aversion"]
        if "min_weight" in kwargs:
            self.min_weight = kwargs["min_weight"]
        if "max_weight" in kwargs:
            self.max_weight = kwargs["max_weight"]

        self.logger.info(f"组合优化方法设置为: {method}, 参数: {kwargs}")

    def get_optimization_stats(self) -> dict[str, float]:
        """获取组合优化统计信息。

        Returns:
            优化统计信息字典

        """
        return {
            "optimization_method": self.optimization_method,
            "risk_aversion": self.risk_aversion,
            "min_weight": self.min_weight,
            "max_weight": self.max_weight,
        }
