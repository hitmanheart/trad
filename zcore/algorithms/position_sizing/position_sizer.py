"""仓位规模计算器模块

提供投资组合的仓位规模计算功能,支持多种仓位分配策略,包括等权重、市值加权、风险平价、最优化等方法,用于确定每个资产的目标仓位.
核心组件:
- PositionSizer: 仓位规模计算器
- 支持多种仓位分配算法
- 约束条件控制和管理
"""

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


class PositionSizingMethod(Enum):
    """仓位分配方法枚举"""

    EQUAL_WEIGHT = "equal_weight"  # 等权重
    MARKET_CAP_WEIGHT = "market_cap_weight"  # 市值加权
    RISK_PARITY = "risk_parity"  # 风险平价
    VOLATILITY_TARGET = "volatility_target"  # 波动率目标
    KELLY_CRITERION = "kelly_criterion"  # 凯利公式
    MINIMUM_VARIANCE = "minimum_variance"  # 最小方差
    MAXIMUM_SHARPE = "maximum_sharpe"  # 最大夏普比率


@dataclass
class PositionConstraints:
    """仓位约束条件"""

    max_position_weight: float = 0.2  # 单个资产最大权重
    min_position_weight: float = 0.01  # 单个资产最小权重
    max_total_weight: float = 1.0  # 总权重上限
    min_total_weight: float = 0.8  # 总权重下限
    max_turnover: float = 0.5  # 最大换手率
    transaction_cost: float = 0.001  # 交易成本
    # 行业/板块约束
    sector_constraints: dict[str, float] = field(default_factory=dict)
    # 风险约束
    max_portfolio_volatility: float = 0.2  # 组合最大波动率
    max_tracking_error: float = 0.05  # 最大跟踪误差

    def validate(self) -> list[str]:
        """验证约束条件的合理性"""
        errors = []
        if self.max_position_weight <= self.min_position_weight:
            errors.append("最大仓位权重必须大于最小仓位权重")
        if self.max_total_weight <= self.min_total_weight:
            errors.append("总权重上限必须大于总权重下限")
        if self.max_position_weight > self.max_total_weight:
            errors.append("单个资产最大权重不能超过总权重上限")
        return errors


@dataclass
class PositionSizingResult:
    """仓位分配结果"""

    positions: dict[str, float]  # 资产仓位字典
    total_weight: float  # 总权重
    expected_return: float = 0.0  # 预期收益
    expected_volatility: float = 0.0  # 预期波动率
    sharpe_ratio: float = 0.0  # 夏普比率
    turnover: float = 0.0  # 换手率
    transaction_costs: float = 0.0  # 交易成本

    def to_dataframe(self) -> pd.DataFrame:
        """转换为DataFrame格式"""
        return pd.DataFrame(
            [
                {"symbol": symbol, "target_position": weight}
                for symbol, weight in self.positions.items()
            ],
        )

    def get_statistics(self) -> dict[str, Any]:
        """获取统计信息"""
        return {
            "total_positions": len(self.positions),
            "total_weight": self.total_weight,
            "max_weight": max(self.positions.values()) if self.positions else 0,
            "min_weight": min(self.positions.values()) if self.positions else 0,
            "expected_return": self.expected_return,
            "expected_volatility": self.expected_volatility,
            "sharpe_ratio": self.sharpe_ratio,
            "turnover": self.turnover,
            "transaction_costs": self.transaction_costs,
        }


class PositionSizer:
    """仓位规模计算器"""

    def __init__(self, constraints: PositionConstraints | None = None):
        """初始化仓位计算器

        Args:
            constraints: 仓位约束条件

        """
        self.constraints = constraints or PositionConstraints()
        self.logger = logger
        # 验证约束条件
        validation_errors = self.constraints.validate()
        if validation_errors:
            raise ValueError(f"约束条件验证失败: {validation_errors}")
        logger.info("仓位规模计算器初始化完成")

    def calculate_positions(
        self,
        method: PositionSizingMethod,
        symbols: list[str],
        current_positions: dict[str, float] | None = None,
        market_data: pd.DataFrame | None = None,
        **kwargs,
    ) -> PositionSizingResult:
        """计算目标仓位

        Args:
            method: 仓位分配方法
            symbols: 资产代码列表
            current_positions: 当前仓位
            market_data: 市场数据
            **kwargs: 其他参数

        Returns:
            仓位分配结果

        """
        try:
            logger.info(f"开始计算仓位,方法: {method.value}, 资产数量: {len(symbols)}")
            # 根据方法选择计算函数
            if method == PositionSizingMethod.EQUAL_WEIGHT:
                result = self._equal_weight_allocation(symbols, **kwargs)
            elif method == PositionSizingMethod.MARKET_CAP_WEIGHT:
                result = self._market_cap_weight_allocation(symbols, market_data, **kwargs)
            elif method == PositionSizingMethod.RISK_PARITY:
                result = self._risk_parity_allocation(symbols, market_data, **kwargs)
            elif method == PositionSizingMethod.VOLATILITY_TARGET:
                result = self._volatility_target_allocation(symbols, market_data, **kwargs)
            elif method == PositionSizingMethod.KELLY_CRITERION:
                result = self._kelly_criterion_allocation(symbols, market_data, **kwargs)
            elif method == PositionSizingMethod.MINIMUM_VARIANCE:
                result = self._minimum_variance_allocation(symbols, market_data, **kwargs)
            elif method == PositionSizingMethod.MAXIMUM_SHARPE:
                result = self._maximum_sharpe_allocation(symbols, market_data, **kwargs)
            else:
                raise ValueError(f"不支持的仓位分配方法: {method}")
            # 应用约束条件
            result = self._apply_constraints(result, current_positions)
            # 计算换手率和交易成本
            if current_positions:
                result.turnover = self._calculate_turnover(result.positions, current_positions)
                result.transaction_costs = result.turnover * self.constraints.transaction_cost
            logger.info(f"仓位计算完成,共{len(result.positions)}个标的")
            return result
        except Exception as e:
            logger.error(f"仓位计算失败: {e}")
            raise

    def _equal_weight_allocation(self, symbols: list[str], **kwargs) -> PositionSizingResult:
        """等权重分配"""
        if not symbols:
            return PositionSizingResult(positions={}, total_weight=0.0)
        weight_per_symbol = 1.0 / len(symbols)
        positions = dict.fromkeys(symbols, weight_per_symbol)
        return PositionSizingResult(positions=positions, total_weight=1.0)

    def _market_cap_weight_allocation(
        self,
        symbols: list[str],
        market_data: pd.DataFrame | None,
        **kwargs,
    ) -> PositionSizingResult:
        """市值加权分配"""
        if market_data is None or "market_cap" not in market_data.columns:
            logger.warning("缺少市值数据,使用等权重分配")
            return self._equal_weight_allocation(symbols)
        # 获取市值数据
        market_caps = {}
        for symbol in symbols:
            symbol_data = market_data[market_data["symbol"] == symbol]
            if not symbol_data.empty:
                market_caps[symbol] = symbol_data["market_cap"].iloc[-1]
        if not market_caps:
            return PositionSizingResult(positions={}, total_weight=0.0)
        # 计算权重
        total_market_cap = sum(market_caps.values())
        positions = {
            symbol: market_cap / total_market_cap for symbol, market_cap in market_caps.items()
        }
        return PositionSizingResult(positions=positions, total_weight=sum(positions.values()))

    def _risk_parity_allocation(
        self,
        symbols: list[str],
        market_data: pd.DataFrame | None,
        **kwargs,
    ) -> PositionSizingResult:
        """风险平价分配"""
        if market_data is None:
            logger.warning("缺少市场数据,使用等权重分配")
            return self._equal_weight_allocation(symbols)
        try:
            # 计算收益率矩阵
            returns_data = self._prepare_returns_data(symbols, market_data)
            if returns_data.empty:
                return PositionSizingResult(positions={}, total_weight=0.0)
            # 计算波动率
            volatilities = returns_data.std()
            # 风险平价:权重与波动率成反比
            inv_volatilities = 1.0 / volatilities
            total_inv_vol = inv_volatilities.sum()
            positions = {
                symbol: inv_vol / total_inv_vol for symbol, inv_vol in inv_volatilities.items()
            }
            return PositionSizingResult(positions=positions, total_weight=sum(positions.values()))
        except Exception as e:
            logger.warning(f"风险平价计算失败: {e},使用等权重分配")
            return self._equal_weight_allocation(symbols)

    def _volatility_target_allocation(
        self,
        symbols: list[str],
        market_data: pd.DataFrame | None,
        target_volatility: float = 0.15,
        **kwargs,
    ) -> PositionSizingResult:
        """波动率目标分配"""
        if market_data is None:
            return self._equal_weight_allocation(symbols)
        try:
            returns_data = self._prepare_returns_data(symbols, market_data)
            if returns_data.empty:
                return PositionSizingResult(positions={}, total_weight=0.0)
            # 计算每个资产的波动率
            volatilities = returns_data.std() * np.sqrt(252)  # 年化波动率
            # 根据目标波动率调整权重
            target_weights = target_volatility / volatilities
            # 标准化权重
            total_weight = target_weights.sum()
            if total_weight > 0:
                positions = {
                    symbol: weight / total_weight for symbol, weight in target_weights.items()
                }
            else:
                positions = {}
            return PositionSizingResult(
                positions=positions,
                total_weight=sum(positions.values()) if positions else 0.0,
            )
        except Exception as e:
            logger.warning(f"波动率目标分配计算失败: {e}")
            return self._equal_weight_allocation(symbols)

    def _kelly_criterion_allocation(
        self,
        symbols: list[str],
        market_data: pd.DataFrame | None,
        risk_free_rate: float = 0.03,
        **kwargs,
    ) -> PositionSizingResult:
        """凯利公式分配"""
        if market_data is None:
            return self._equal_weight_allocation(symbols)
        try:
            returns_data = self._prepare_returns_data(symbols, market_data)
            if returns_data.empty:
                return PositionSizingResult(positions={}, total_weight=0.0)
            # 计算预期收益和方差
            mean_returns = returns_data.mean() * 252  # 年化收益
            variances = returns_data.var() * 252  # 年化方差
            # 凯利公式:f = (μ - r) / σ²
            kelly_weights = (mean_returns - risk_free_rate) / variances
            # 处理负权重和异常值
            kelly_weights = kelly_weights.clip(0, 1)
            # 标准化权重
            total_weight = kelly_weights.sum()
            if total_weight > 0:
                positions = {
                    symbol: weight / total_weight for symbol, weight in kelly_weights.items()
                }
            else:
                positions = {}
            return PositionSizingResult(
                positions=positions,
                total_weight=sum(positions.values()) if positions else 0.0,
            )
        except Exception as e:
            logger.warning(f"凯利公式分配计算失败: {e}")
            return self._equal_weight_allocation(symbols)

    def _minimum_variance_allocation(
        self,
        symbols: list[str],
        market_data: pd.DataFrame | None,
        **kwargs,
    ) -> PositionSizingResult:
        """最小方差分配"""
        # 这里简化实现,实际应该使用二次规划求解
        return self._risk_parity_allocation(symbols, market_data, **kwargs)

    def _maximum_sharpe_allocation(
        self,
        symbols: list[str],
        market_data: pd.DataFrame | None,
        **kwargs,
    ) -> PositionSizingResult:
        """最大夏普比率分配"""
        # 这里简化实现,实际应该使用均值-方差优化
        return self._volatility_target_allocation(symbols, market_data, **kwargs)

    def _prepare_returns_data(self, symbols: list[str], market_data: pd.DataFrame) -> pd.DataFrame:
        """准备收益率数据"""
        returns_data = pd.DataFrame()
        for symbol in symbols:
            symbol_data = market_data[market_data["symbol"] == symbol].copy()
            if "close" in symbol_data.columns:
                # 计算收益率
                symbol_data = symbol_data.sort_values("date")
                returns = symbol_data["close"].pct_change().dropna()
                returns_data[symbol] = returns
        return returns_data

    def _apply_constraints(
        self,
        result: PositionSizingResult,
        current_positions: dict[str, float] | None,
    ) -> PositionSizingResult:
        """应用约束条件"""
        positions = result.positions.copy()
        # 应用仓位权重约束
        for symbol in list(positions.keys()):
            weight = positions[symbol]
            # 最小权重约束
            if weight < self.constraints.min_position_weight:
                del positions[symbol]
                continue
            # 最大权重约束
            if weight > self.constraints.max_position_weight:
                positions[symbol] = self.constraints.max_position_weight
        # 重新标准化权重
        total_weight = sum(positions.values())
        if total_weight > self.constraints.max_total_weight:
            scale_factor = self.constraints.max_total_weight / total_weight
            positions = {symbol: weight * scale_factor for symbol, weight in positions.items()}
        # 更新结果
        result.positions = positions
        result.total_weight = sum(positions.values())
        return result

    def _calculate_turnover(
        self,
        new_positions: dict[str, float],
        current_positions: dict[str, float],
    ) -> float:
        """计算换手率"""
        all_symbols = set(new_positions.keys()) | set(current_positions.keys())
        turnover = 0.0
        for symbol in all_symbols:
            new_weight = new_positions.get(symbol, 0.0)
            current_weight = current_positions.get(symbol, 0.0)
            turnover += abs(new_weight - current_weight)
        return turnover / 2.0  # 双向计算,所以除以2

    def get_optimization_summary(self, result: PositionSizingResult) -> dict[str, Any]:
        """获取优化摘要"""
        return {
            "allocation_summary": result.get_statistics(),
            "constraint_compliance": self._check_constraint_compliance(result),
            "risk_metrics": self._calculate_risk_metrics(result),
        }

    def _check_constraint_compliance(self, result: PositionSizingResult) -> dict[str, bool]:
        """检查约束条件合规性"""
        positions = result.positions
        compliance = {
            "total_weight_within_bounds": (
                self.constraints.min_total_weight
                <= result.total_weight
                <= self.constraints.max_total_weight
            ),
            "position_weights_within_bounds": all(
                self.constraints.min_position_weight
                <= weight
                <= self.constraints.max_position_weight
                for weight in positions.values()
            ),
            "turnover_within_limit": result.turnover <= self.constraints.max_turnover,
        }
        return compliance

    def _calculate_risk_metrics(self, result: PositionSizingResult) -> dict[str, float]:
        """计算风险指标"""
        positions = result.positions
        if not positions:
            return {}
        weights = list(positions.values())
        return {
            "concentration_risk": max(weights) if weights else 0.0,
            "diversification_ratio": len(positions),
            "weight_variance": float(np.var(weights)) if weights else 0.0,
            "effective_number_of_positions": 1.0 / sum(w**2 for w in weights) if weights else 0.0,
        }


# ==================== 工厂函数 ====================
def create_position_sizer(constraints: PositionConstraints | None = None) -> PositionSizer:
    """创建仓位计算器实例

    Args:
        constraints: 仓位约束条件

    Returns:
        PositionSizer实例

    """
    return PositionSizer(constraints)


# ==================== 导出接口 ====================
__all__ = [
    "PositionConstraints",
    "PositionSizer",
    "PositionSizingMethod",
    "PositionSizingResult",
    "create_position_sizer",
]
