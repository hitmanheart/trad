"""奖励函数契约定义

定义奖励函数抽象层的接口规范、数据结构和类型约束。
确保跨模块调用的一致性和类型安全。
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from share.types.business_types import TraderType


class RewardFunctionType(Enum):
    """奖励函数类型枚举"""

    SHARPE_RATIO = "sharpe_ratio"
    MAX_DRAWDOWN = "max_drawdown"
    RISK_ADJUSTED_RETURN = "risk_adjusted_return"
    PROFIT_FACTOR = "profit_factor"
    WIN_RATE = "win_rate"
    VOLATILITY_PENALTY = "volatility_penalty"
    TOTAL_RETURN = "total_return"
    SORTINO_RATIO = "sortino_ratio"
    CUSTOM = "custom"


@dataclass
class RewardFunctionConfig:
    """奖励函数配置"""

    name: str
    function_type: RewardFunctionType
    reward_registry: dict[str, Any] = field(default_factory=dict)
    parameters: dict[str, Any] | None = None
    enabled: bool = True
    trader_types: list[TraderType] | None = None  # None表示适用于所有类型
    description: str | None = None
    weight: float = 1.0

    def __post_init__(self) -> None:
        if self.parameters is None:
            self.parameters = {}


@dataclass
class RewardCalculationContext:
    """奖励计算上下文"""

    trader_type: TraderType
    performance_metrics: dict[str, float]
    historical_data: dict[str, Any] | None = None
    metadata: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.historical_data is None:
            self.historical_data = {}
        if self.metadata is None:
            self.metadata = {}


@dataclass
class RewardResult:
    """奖励计算结果"""

    value: float
    function_name: str
    weight: float = 1.0
    weighted_value: float | None = None
    confidence: float = 1.0  # 添加confidence字段，默认为1.0
    components: dict[str, float] | None = None  # 添加components字段用于详细分解
    metadata: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.weighted_value is None:
            self.weighted_value = self.value * self.weight
        if self.components is None:
            self.components = {}
        if self.metadata is None:
            self.metadata = {}


class IRewardFunction(ABC):
    """奖励函数抽象接口"""

    @abstractmethod
    def calculate(self, context: RewardCalculationContext) -> float:
        """计算奖励值

        Args:
            context: 奖励计算上下文

        Returns:
            float: 奖励值 (通常在0-1之间)

        Raises:
            ValueError: 当输入参数无效时
            RuntimeError: 当计算过程出错时

        """

    @abstractmethod
    def get_name(self) -> str:
        """获取奖励函数名称"""

    @abstractmethod
    def get_type(self) -> RewardFunctionType:
        """获取奖励函数类型"""

    @abstractmethod
    def is_applicable(self, trader_type: TraderType) -> bool:
        """检查是否适用于指定的交易者类型"""

    def validate_context(self, context: RewardCalculationContext) -> bool:
        """验证计算上下文是否有效"""
        return (
            context is not None
            and context.trader_type is not None
            and context.performance_metrics is not None
        )


class IRewardFunctionRegistry(ABC):
    """奖励函数注册表接口"""

    @abstractmethod
    def register(self, config: RewardFunctionConfig, function: IRewardFunction) -> None:
        """注册奖励函数"""

    @abstractmethod
    def unregister(self, name: str) -> bool:
        """注销奖励函数"""

    @abstractmethod
    def get_function(self, name: str) -> IRewardFunction | None:
        """获取奖励函数"""

    @abstractmethod
    def get_functions_for_trader_type(self, trader_type: TraderType) -> list[IRewardFunction]:
        """获取适用于指定交易者类型的奖励函数"""

    @abstractmethod
    def calculate_total_reward(self, context: RewardCalculationContext) -> dict[str, RewardResult]:
        """计算总奖励"""


# 类型别名
RewardFunctionCallable = Callable[[RewardCalculationContext], float]
RewardWeights = dict[str, float]
RewardConfigMap = dict[str, RewardFunctionConfig]
